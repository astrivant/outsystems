"""
Require an explicit opt-in before the client sends work to configured live API endpoints.
"""

from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    Register the disposable live-API fixture boundary.

    Args:
        parser (pytest.Parser): Active test parser.

    Returns:
        None: Ordinary tests retain their mock-transport boundary.
    """
    parser.addoption("--live-api", action="store_true", default=False)
