"""
Expose bounded client diagnostics while retaining stable work for safe recovery.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from outsystems_client.models import WorkRequest


class ClientError(RuntimeError):
    """
    Retain an operation's status and work identity without including payloads in error text.

    Attributes:
        status_code (int | None): Remote response status, otherwise a local failure.
        work (WorkRequest | None): Original immutable write retained for a retry.
    """

    status_code: int | None
    work: WorkRequest | None

    def __init__(self, message: str, status_code: int | None = None, work: WorkRequest | None = None) -> None:
        """
        Initialize a bounded diagnostic and its caller-owned recovery context.

        Args:
            message (str): Static diagnostic excluding endpoints, headers and response payloads.
            status_code (int | None): Remote response status.
            work (WorkRequest | None): Original write request.
        """
        super().__init__(message)
        self.status_code = status_code
        self.work = work


class ProtocolError(ClientError):
    """
    Report a malformed or mismatched response before accepting its business outcome.
    """


class TransportError(ClientError):
    """
    Preserve a write identity when delivery remains uncertain after bounded attempts.
    """


class CompletionTimeout(ClientError):
    """
    Preserve queued work whose durable receipt exceeded the polling deadline.
    """
