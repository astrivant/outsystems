"""
Define bounded diagnostics shared by the queue API and collector.
"""

from __future__ import annotations


class InvalidWork(ValueError):
    """
    A work envelope violates the supported order contract.
    """


class DependencyUnavailable(RuntimeError):
    """
    A dependency failed before its required acknowledgement boundary.
    """


class ConflictingWork(ValueError):
    """
    A request identity already belongs to a different item.
    """


class BackupError(RuntimeError):
    """
    Report a bounded recovery-chain failure while retaining unpublished files.
    """
