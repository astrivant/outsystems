"""
Keep real SQL execution an explicit local or native-CI entrypoint.
"""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    Register opt-in Docker-backed SQL acceptance.

    Args:
        parser (pytest.Parser): Active test command parser.

    Returns:
        None: Ordinary source checks retain their credential-free in-memory boundary.
    """
    parser.addoption("--native-sql", action="store_true", default=False)
