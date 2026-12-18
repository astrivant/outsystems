"""
Bind reviewed work-graph inputs and exports to an explicit source-owned receipt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from pathlib import Path

LOGGER = logging.getLogger(__name__)
FILES = ("work.json", "work.md", "work.mmd")


def expected(root: Path) -> dict[str, str]:
    """
    Hash the complete bounded regular-file graph input and export set.

    Args:
        root (Path): Existing project root containing the reviewed evidence directory.

    Returns:
        dict[str, str]: Exact relative filenames and their SHA-256 content identities.

    Raises:
        ValueError: A graph resource is a symlink, exceeds its bound or leaves the project.
    """
    directory = root / ".github/review-evidence"
    result = {}
    for name in FILES:
        path = directory / name
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 1024 * 1024:
            raise ValueError("Work graph resources require bounded regular project files")
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def check(root: Path) -> None:
    """
    Require reviewed source and exports to match their committed byte identities.

    Args:
        root (Path): Existing project root owning the metadata receipt.

    Returns:
        None: Every reviewed resource matches the receipt.

    Raises:
        ValueError: A source/export changed after receipt review.
    """
    receipt = root / ".github/review-evidence/work.sha256.json"
    if json.loads(receipt.read_text()) != expected(root):
        raise ValueError("Work graph receipt is stale; review the graph and exports, then run python -m scripts.work_graph --write")


def main() -> None:
    """
    Check graph freshness or explicitly seal reviewed source and export hashes.

    Returns:
        None: The current receipt is checked or explicitly refreshed.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="record the current reviewed source and export bytes")
    parser.add_argument("--debug", action="store_true")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if arguments.debug else logging.INFO, format="%(levelname)s %(message)s")
    root = Path(__file__).resolve().parents[1]
    LOGGER.info("Work graph freshness check started")
    if arguments.write:
        (root / ".github/review-evidence/work.sha256.json").write_text(json.dumps(expected(root), indent=2) + "\n")
    check(root)
    LOGGER.info("Work graph freshness check passed")


if __name__ == "__main__":
    main()
