"""
Expose typed OutSystems calls and one centralized environment snapshot.
"""

from __future__ import annotations

import os

from outsystems_client.async_client import AsyncClient
from outsystems_client.client import Client
from outsystems_client.configuration import Configuration
from outsystems_client.models import InventoryItem, Outcome, WorkRequest

env: dict[str, str] = dict(os.environ)

__all__ = ["AsyncClient", "Client", "Configuration", "InventoryItem", "Outcome", "WorkRequest", "env"]
