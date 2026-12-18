"""
Exercise GKE version selection and metadata freshness without credentials or remote I/O.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.schemas.discovery import policy, read, resolve, select
from scripts.schemas.exceptions import SchemaError
from scripts.schemas.records import NativeSource


@pytest.fixture
def schema_root(tmp_path: Path) -> Path:
    """
    Supply an isolated checkout with the supported synthetic selection policy.

    Args:
        tmp_path (Path): Isolated test-owned filesystem root.

    Returns:
        Path: Root with a complete project policy and empty metadata cache.
    """
    folder = tmp_path / ".config/schemas"
    folder.mkdir(parents=True)
    (folder / "policy.json").write_text(json.dumps({"channel": "REGULAR", "minor_count": 3, "refresh_seconds": 86400}))
    return tmp_path


def feed(additions: list[str], removals: list[str] | None = None) -> bytes:
    """
    Build a bounded synthetic Atom entry with explicit availability categories.

    Args:
        additions (list[str]): Exact synthetic versions added by this entry.
        removals (list[str] | None): Exact synthetic versions withdrawn by this entry.

    Returns:
        bytes: UTF-8 Atom feed preserving the official nested-list structure.
    """

    def listing(label: str, versions: list[str]) -> str:
        """
        Represent one explicit version-list category in feed HTML.

        Args:
            label (str): Parent availability label.
            versions (list[str]): Exact child-list versions.

        Returns:
            str: HTML parent item and nested version list.
        """
        return "<li>" + label + "<ul>" + "".join("<li>" + version + "</li>" for version in versions) + "</ul></li>"

    body = listing("The following versions are now available in the Regular channel:", additions)
    body += listing("The following versions are no longer available in the Regular channel:", removals or [])
    # Defaults and preview notices carry versions yet belong outside the admitted availability list.
    body += "<li>Version 9.99.99-gke.999 is now the default.</li><li>Alpha 9.99.0-gke.999+preview is now available.</li>"
    xml = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><updated>2026-01-02T00:00:00Z</updated>'
    return (xml + '<content type="html"><![CDATA[<ul>' + body + "</ul>]]></content></entry></feed>").encode()


def test_select_uses_numeric_builds_and_excludes_removed_and_preview_versions() -> None:
    """
    Preserve distinct minor coverage and exclude unrelated release-note numbers.

    Returns:
        None: Exactly the newest available stable build from each of three minors is retained.
    """
    content = feed(["1.35.9-gke.9", "1.35.10-gke.8", "1.35.10-gke.10", "1.36.2-gke.2", "1.37.1-gke.1", "1.38.0-gke.5"], ["1.38.0-gke.5"])
    targets = select(content, 3)
    assert [target.gke for target in targets] == ["1.37.1-gke.1", "1.36.2-gke.2", "1.35.10-gke.10"]
    assert select(content, 3) == targets


def test_select_requires_complete_minor_coverage() -> None:
    """
    Fail discovery when the feed lacks the configured compatibility coverage.

    Returns:
        None: Incomplete or malformed upstream input yields a domain diagnostic.
    """
    with pytest.raises(SchemaError, match="minor coverage"):
        select(feed(["1.37.1-gke.1"]), 3)
    with pytest.raises(SchemaError, match="dated entries"):
        select(b"<html/>", 3)


def test_fresh_cache_is_reused_and_failed_stale_refresh_stays_failed(schema_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Exercise observation epochs rather than treating a restored cache as current.

    Args:
        schema_root (Path): Isolated policy and cache root.
        monkeypatch (pytest.MonkeyPatch): Scoped public-source adapter replacement.

    Returns:
        None: Fresh metadata avoids I/O; stale refresh failure preserves earlier bytes and fails.
    """
    monkeypatch.setattr("scripts.schemas.discovery.git", lambda *args: "a" * 40 + "\trefs/heads/master")
    monkeypatch.setattr(
        "scripts.schemas.discovery.capture",
        lambda root, targets: tuple(NativeSource(target.kubernetes, "b" * 40, "c" * 64, "d" * 64) for target in targets),
    )
    content = feed(["1.35.10-gke.1", "1.36.2-gke.1", "1.37.1-gke.1"])
    first = resolve(schema_root, 100, fetch=lambda url, limit: content)

    def unavailable(url: str, limit: int) -> bytes:
        """
        Represent a failed source lookup without supplying stale replacement data.

        Args:
            url (str): Requested public source URL.
            limit (int): Bounded response size.

        Returns:
            bytes: This failing adapter always raises before returning data.

        Raises:
            OSError: The synthetic remote source remains unavailable.
        """
        raise OSError("synthetic source unavailable")

    assert resolve(schema_root, 101, fetch=unavailable) == first
    before = (schema_root / ".cache/schemas/matrix.json").read_bytes()
    with pytest.raises(OSError, match="unavailable"):
        resolve(schema_root, 86500, fetch=unavailable)
    assert (schema_root / ".cache/schemas/matrix.json").read_bytes() == before
    with pytest.raises(SchemaError, match="stale"):
        read(schema_root, 86500)
    with pytest.raises(SchemaError, match="stale"):
        read(schema_root, 99)


def test_policy_preserves_scalar_types(schema_root: Path) -> None:
    """
    Reject implicit conversion at the external configuration boundary.

    Args:
        schema_root (Path): Isolated policy and cache root.

    Returns:
        None: A numeric string remains invalid rather than becoming an integer.
    """
    path = schema_root / ".config/schemas/policy.json"
    settings = json.loads(path.read_text())
    settings["refresh_seconds"] = "86400"
    path.write_text(json.dumps(settings))
    with pytest.raises(SchemaError, match="typed"):
        policy(schema_root)
