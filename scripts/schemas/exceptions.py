"""
Define schema-source and compatibility admission failures without transport dependencies.
"""

from __future__ import annotations


class SchemaError(ValueError):
    """
    Report a source, cache or compatibility target outside the declared contract.
    """
