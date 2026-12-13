"""
Own the process environment snapshot for the OutSystems queue runtime.
"""

from __future__ import annotations

import os

env: dict[str, str] = dict(os.environ)

__all__ = ["env"]
