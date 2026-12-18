"""
Share one frozen, integrity-checked Kubernetes schema source across each compatibility job.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from scripts.schemas.discovery import read
from scripts.schemas.records import Snapshot
from scripts.schemas.runtime import prepare

ROOT = Path(__file__).resolve().parents[2]


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    Register the exact compatibility coordinate supplied by the maintained check entrypoint.

    Args:
        parser (pytest.Parser): Active pytest argument registry.

    Returns:
        None: The selected Kubernetes patch can be consumed by the shared fixture.
    """
    parser.addoption("--kubernetes-version", default=None)


@pytest.fixture(scope="session")
def schema_snapshot(pytestconfig: pytest.Config) -> Snapshot:
    """
    Fetch only the selected schema subtree at the run's frozen upstream commit.

    Args:
        pytestconfig (pytest.Config): Parsed compatibility coordinate for this invocation.

    Returns:
        Snapshot: Verified strict schema tree and original upstream license.
    """
    manifest = read(ROOT, int(time.time()))
    selected = pytestconfig.getoption("kubernetes_version")
    version = selected if isinstance(selected, str) else manifest.targets[0].kubernetes
    return prepare(ROOT, manifest, version)
