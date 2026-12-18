"""
Reject changed work inputs or exports until an explicit review receipt is refreshed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.work_graph import FILES, check, expected


@pytest.mark.parametrize("changed", FILES)
def test_reviewed_graph_rejects_changed_resource(tmp_path: Path, changed: str) -> None:
    """
    Exercise the current check and each source/export mutation independently.

    Args:
        tmp_path (Path): Isolated metadata owner.
        changed (str): Selected input or export filename.

    Returns:
        None: The original resources pass and a later change fails without rewriting the receipt.
    """
    directory = tmp_path / ".github/review-evidence"
    directory.mkdir(parents=True)
    for name in FILES:
        (directory / name).write_text("reviewed")
    receipt = directory / "work.sha256.json"
    receipt.write_text(json.dumps(expected(tmp_path)))
    original = receipt.read_bytes()
    check(tmp_path)
    (directory / changed).write_text("changed")
    with pytest.raises(ValueError, match="stale"):
        check(tmp_path)
    assert receipt.read_bytes() == original
