"""
Preserve complete official CRD-root validation and reject corrupted cached source bytes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.schemas.exceptions import SchemaError
from scripts.schemas.native import COMPONENT, capture, prepare
from scripts.schemas.records import NativeSource, Target


def test_official_root_keeps_components_and_rejects_corrupted_cache(tmp_path: Path) -> None:
    """
    Retain the complete component tree while binding every cached input to its digest.

    Args:
        tmp_path (Path): Isolated source-cache root.

    Returns:
        None: The derived root references the original component and changed bytes fail admission.
    """
    document = {"components": {"schemas": {COMPONENT: {"type": "object"}, "helper": {"type": "string"}}}}
    body = json.dumps(document).encode()
    license_bytes = b"Synthetic upstream license\n"
    source = NativeSource("1.37.1", "a" * 40, hashlib.sha256(body).hexdigest(), hashlib.sha256(license_bytes).hexdigest())
    folder = tmp_path / ".cache/schemas/kubernetes" / source.revision
    folder.mkdir(parents=True)
    (folder / "openapi.json").write_bytes(body)
    (folder / "LICENSE").write_bytes(license_bytes)
    derived = json.loads(prepare(tmp_path, source).read_bytes())
    assert derived["$ref"] == "#/components/schemas/" + COMPONENT
    assert derived["components"] == document["components"]
    assert (folder / "LICENSE").read_bytes() == license_bytes
    (folder / "openapi.json").write_bytes(b"{}")
    with pytest.raises(SchemaError, match="frozen matrix"):
        prepare(tmp_path, source)


def test_capture_requires_the_actual_root_component(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reject a catalog containing helper types alone before compatibility workers begin.

    Args:
        tmp_path (Path): Isolated source-cache root.
        monkeypatch (pytest.MonkeyPatch): Scoped public-source adapter replacements.

    Returns:
        None: Missing root coverage yields an explicit source-admission failure.
    """
    monkeypatch.setattr("scripts.schemas.native.git", lambda *args: "a" * 40 + "\trefs/tags/v1.37.1^{}")
    monkeypatch.setattr("scripts.schemas.native.public_bytes", lambda *args: b'{"components":{"schemas":{"helper":{}}}}')
    with pytest.raises(SchemaError, match="root component"):
        capture(tmp_path, (Target("1.37.1", "1.37.1-gke.1"),))
