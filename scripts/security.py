"""
Project the universal Poetry lock into exact third-party vulnerability-audit requirements.
"""

from __future__ import annotations

import logging
import re
import tomllib
from pathlib import Path

from attrs import frozen
from cattrs import Converter

LOGGER = logging.getLogger(__name__)


@frozen
class LockedDistribution:
    """
    Select package identity and origin from Poetry's authoritative universal lock.

    Attributes:
        name (str): Exact distribution name.
        version (str): Exact locked version, including platform-independent records.
        source (dict[str, str] | None): Optional Poetry origin metadata.
    """

    name: str
    version: str
    source: dict[str, str] | None = None


def requirements(content: str) -> str:
    """
    Keep every published dependency while excluding the declared first-party path package.

    Args:
        content (str): Unmodified committed Poetry lock text.

    Returns:
        str: Stable exact requirements across all platforms and dependency groups.

    Raises:
        ValueError: Lock version, distribution identity or package origin is unsupported.
    """
    lock = tomllib.loads(content)
    if lock.get("metadata", {}).get("lock-version") != "2.1" or not isinstance(lock.get("package"), list):
        raise ValueError("Security auditing requires the supported universal Poetry lock")
    packages = Converter().structure(lock["package"], list[LockedDistribution])
    selected: set[str] = set()
    for package in packages:
        if package.source is not None:
            if package.name == "outsystems-client" and package.source == {"type": "directory", "url": "pkg/outsystems-client"}:
                continue
            raise ValueError("Review the audit contract for this explicit package origin")
        if (
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", package.name) is None
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!+_-]*", package.version) is None
        ):
            raise ValueError("Audit package identities require exact bounded requirement tokens")
        selected.add(package.name + "==" + package.version)
    if not selected:
        raise ValueError("The third-party audit requires a measured dependency scope")
    return "\n".join(sorted(selected)) + "\n"


def prepare(root: Path) -> Path:
    """
    Write a cache-only audit projection without querying registries or resolving packages.

    Args:
        root (Path): Existing repository containing the committed universal lock.

    Returns:
        Path: Exact third-party requirements consumed by the pinned auditor.
    """
    LOGGER.info("Universal dependency audit projection started")
    result = requirements((root / "poetry.lock").read_text())
    path = root / ".cache/validation/dependency-requirements.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result)
    LOGGER.info("Universal dependency audit projection completed: packages=%s", len(result.splitlines()))
    return path
