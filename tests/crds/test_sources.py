"""
Reject coercion, dependency drift and changed source archives at the I/O boundary.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cattrs import Converter

from scripts.crds.cli import source_lock
from scripts.crds.compiler import digest
from scripts.crds.exceptions import CompilationError
from scripts.crds.records import Source, SourceLock


def declared(tmp_path: Path) -> Path:
    """
    Write one complete synthetic, hash-bound dependency declaration.

    Args:
        tmp_path (Path): Isolated fixture checkout.

    Returns:
        Path: Owning project root with a source lock and synthetic archive.
    """
    lock = b"dependencies:\n- name: example\n  version: 1.0.0\n  repository: https://charts.example.invalid\n"
    archive = b"Synthetic public archive bytes"
    chart = tmp_path / "helm/outsystems"
    (chart / "charts").mkdir(parents=True)
    (chart / "Chart.lock").write_bytes(lock)
    (chart / "charts/example-1.0.0.tgz").write_bytes(archive)
    config = tmp_path / ".config/crd-sources.lock.json"
    config.parent.mkdir()
    source = Source(
        "example",
        "1.0.0",
        "https://charts.example.invalid",
        digest(archive),
        "https://raw.githubusercontent.com/example/LICENSE",
        "a" * 64,
        {"crds.install": True},
    )
    config.write_text(json.dumps(Converter().unstructure(SourceLock(1, digest(lock), (source,)))))
    return tmp_path


def test_source_lock_accepts_exact_sources_without_mutation(tmp_path: Path) -> None:
    """
    Read a complete source declaration while preserving all supplied bytes.

    Args:
        tmp_path (Path): Isolated fixture checkout.

    Returns:
        None: Exact source ownership and content identity remain stable.
    """
    root = declared(tmp_path)
    path = root / ".config/crd-sources.lock.json"
    before = path.read_bytes()
    lock, identity = source_lock(root)
    assert lock.sources[0].name == "example"
    assert identity == digest(before)
    assert path.read_bytes() == before


@pytest.mark.parametrize("problem", ["boolean", "version", "extra", "archive", "dependency"])
def test_source_lock_rejects_independent_drift(tmp_path: Path, problem: str) -> None:
    """
    Reject malformed scalars, undeclared fields and changed source bytes before rendering.

    Args:
        tmp_path (Path): Isolated fixture checkout.
        problem (str): Independently corrupted source contract.

    Returns:
        None: Rejected sources stop before any Helm process or network request.
    """
    root = declared(tmp_path)
    path = root / ".config/crd-sources.lock.json"
    value = json.loads(path.read_text())
    if problem == "boolean":
        value["sources"][0]["overrides"]["crds.install"] = "false"
    elif problem == "version":
        value["version"] = True
    elif problem == "extra":
        value["unreviewed"] = "source"
    elif problem == "dependency":
        value["sources"][0]["version"] = "2.0.0"
    else:
        (root / "helm/outsystems/charts/example-1.0.0.tgz").write_bytes(b"Different synthetic bytes")
    path.write_text(json.dumps(value))
    with pytest.raises(CompilationError):
        source_lock(root)
