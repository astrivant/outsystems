"""
Own the process environment snapshot for the OutSystems queue runtime.
"""

from __future__ import annotations

import os

env: dict[str, str] = dict(os.environ)


def refresh(name: str) -> str | None:
    """
    Refresh one process input while preserving the shared mapping object.

    Args:
        name (str): Explicit environment variable selected by an integration boundary.

    Returns:
        str | None: Current value, preserving an empty value separately from absence.
    """
    value = os.environ.get(name)
    if value is None:
        env.pop(name, None)
    else:
        env[name] = value
    return value


__all__ = ["env", "refresh"]
