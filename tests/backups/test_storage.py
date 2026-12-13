"""
Exercise the real tar codec against isolated in-memory object handles.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

import pytest
from attrs import evolve
from outsystems.backups.models import Manifest, codec
from outsystems.backups.storage import GcsStore
from outsystems.exceptions import BackupError

from tests.backups.support import SqlFixture


def payload(tmp_path: Path) -> tuple[Path, Manifest]:
    """
    Build synthetic native bytes with an exact manifest.

    Args:
        tmp_path (Path): Test-owned file directory.

    Returns:
        tuple[Path, Manifest]: Source file and verified expected metadata.
    """
    path = tmp_path / "source.native"
    sql = SqlFixture()
    sql.capture(path, "full")
    return path, Manifest(
        1, 0, None, "database/archives/base.tar.gz", sql.header(path), hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size
    )


def test_real_archive_round_trip_and_conditional_upload(tmp_path: Path) -> None:
    """
    Encode real tar/gzip bytes and require create-only storage conditions.

    Args:
        tmp_path (Path): Test-owned source and destination directory.

    Returns:
        None: The codec preserves native data and fences both immutable writes.
    """
    source, manifest = payload(tmp_path)
    encoded = io.BytesIO()
    archive, target = MagicMock(), MagicMock()
    archive.exists.return_value = False
    archive.open.return_value.__enter__.return_value = encoded
    archive.size = 1
    with patch("outsystems.backups.storage.storage.Client") as client:
        client.return_value.bucket.return_value.blob.side_effect = [archive, target]
        store = GcsStore("synthetic-archives", "database")
        store.publish("database/manifests/base.json", manifest, source, Event())
    archive.open.assert_called_once()
    assert archive.open.call_args.kwargs["if_generation_match"] == 0
    assert target.upload_from_string.call_args.kwargs["if_generation_match"] == 0
    incoming = MagicMock()
    incoming.open.return_value.__enter__.return_value = io.BytesIO(encoded.getvalue())
    with patch("outsystems.backups.storage.storage.Client") as client:
        client.return_value.bucket.return_value.blob.return_value = incoming
        GcsStore("synthetic-archives", "database").extract(manifest, tmp_path / "restored.native", Event())
    assert (tmp_path / "restored.native").read_bytes() == source.read_bytes()


@pytest.mark.parametrize("violation", ["traversal", "duplicate", "symlink", "digest"])
def test_malformed_archive_rejected(tmp_path: Path, violation: str) -> None:
    """
    Reject path injection, repeated members, links and corrupted native bytes.

    Args:
        tmp_path (Path): Test-owned temporary files.
        violation (str): Injected archive error.

    Returns:
        None: Invalid remote data fails before a usable restore payload is returned.
    """
    source, manifest = payload(tmp_path)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        entries = [("manifest.json", json.dumps(codec.unstructure(manifest)).encode()), ("database.native", source.read_bytes())]
        if violation == "traversal":
            entries[1] = ("../escape", source.read_bytes())
        elif violation == "duplicate":
            entries.append(entries[1])
        elif violation == "digest":
            entries[1] = ("database.native", b"x" * manifest.size)
        for name, data in entries:
            item = tarfile.TarInfo(name)
            item.size = len(data)
            if violation == "symlink" and name == "database.native":
                item.type = tarfile.SYMTYPE
                item.linkname = "../escape"
            archive.addfile(item, io.BytesIO(data))
    with patch("outsystems.backups.storage.storage.Client") as client:
        client.return_value.bucket.return_value.blob.return_value.open.return_value.__enter__.return_value = io.BytesIO(buffer.getvalue())
        with pytest.raises(BackupError):
            GcsStore("synthetic-archives", "database").extract(manifest, tmp_path / "destination", Event())
    assert not (tmp_path.parent / "escape").exists()


def test_changed_source_aborts_before_object_commit(tmp_path: Path) -> None:
    """
    Detect source mutation while the resumable upload can still be terminated.

    Args:
        tmp_path (Path): Test-owned source file directory.

    Returns:
        None: The SDK upload context receives the failure and the manifest stays unpublished.
    """
    source, manifest = payload(tmp_path)
    with patch("outsystems.backups.storage.storage.Client") as client:
        blob = client.return_value.bucket.return_value.blob.return_value
        blob.exists.return_value = False
        blob.open.return_value.__enter__.return_value = io.BytesIO()
        with pytest.raises(BackupError, match="changed"):
            GcsStore("synthetic-archives", "database").publish(
                "database/manifests/base.json", evolve(manifest, sha256="0" * 64), source, Event()
            )
        assert blob.open.return_value.__exit__.call_args.args[0] is BackupError
        blob.upload_from_string.assert_not_called()


def test_object_reference_stays_inside_chain() -> None:
    """
    Reject references outside the configured storage prefix before SDK access.

    Returns:
        None: Cross-chain access produces a domain diagnostic.
    """
    with patch("outsystems.backups.storage.storage.Client") as client:
        store = GcsStore("synthetic-archives", "database")
        for key in ("other/file", "database/../escape"):
            with pytest.raises(BackupError):
                store.blob(key)
        client.return_value.bucket.return_value.blob.assert_not_called()
