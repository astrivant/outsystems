"""
Verify universal audit coverage and explicit first-party origin exclusion.
"""

from __future__ import annotations

import pytest

from scripts.security import requirements


def test_universal_lock_keeps_platform_records_and_excludes_only_the_declared_client() -> None:
    """
    Project exact locked identities without inspecting the current installed platform.

    Returns:
        None: Platform-specific packages remain audited and projection is deterministic.
    """
    text = """
[[package]]
name = "example-windows-dependency"
version = "1.2.3"
markers = "sys_platform == 'win32'"
[[package]]
name = "outsystems-client"
version = "0.1.0"
source = {type = "directory", url = "pkg/outsystems-client"}
[metadata]
lock-version = "2.1"
"""
    assert requirements(text) == "example-windows-dependency==1.2.3\n"
    with pytest.raises(ValueError):
        requirements(text.replace("pkg/outsystems-client", "../unreviewed"))
    with pytest.raises(ValueError):
        requirements(text.replace('lock-version = "2.1"', 'lock-version = "future"'))
