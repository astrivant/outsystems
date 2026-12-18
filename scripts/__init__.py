"""
Own the tooling process environment captured at command startup.
"""

from __future__ import annotations

import os

__all__ = ["env"]

env: dict[str, str] = dict(os.environ)
