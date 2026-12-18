"""
Share bounded JSON decoding and retry policy between synchronous and asynchronous calls.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from typing import TYPE_CHECKING

from outsystems_client.exceptions import ProtocolError

if TYPE_CHECKING:
    from outsystems_client.configuration import Configuration

RETRY_STATUSES = frozenset(
    (HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.BAD_GATEWAY, HTTPStatus.SERVICE_UNAVAILABLE, HTTPStatus.GATEWAY_TIMEOUT)
)


def decode(value: bytes) -> object:
    """
    Decode one bounded UTF-8 API response.

    Args:
        value (bytes): Already size-checked body.

    Returns:
        object: External JSON requiring operation-specific validation.

    Raises:
        ProtocolError: JSON encoding or nesting is invalid.
    """
    try:
        return json.loads(value)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProtocolError("The API response requires valid JSON") from error


def retry_delay(configuration: Configuration, attempt: int, retry_after: str | None, now: datetime) -> float | None:
    """
    Bound exponential retries while respecting a server's later Retry-After boundary.

    Args:
        configuration (Configuration): Explicit retry limits.
        attempt (int): Zero-based completed attempt.
        retry_after (str | None): Optional response header.
        now (datetime): Caller-supplied UTC observation time.

    Returns:
        float | None: Delay in seconds, or None when the retry falls outside its budget.
    """
    if attempt + 1 >= configuration.attempts:
        return None
    delay = configuration.backoff * 2**attempt
    if retry_after:
        try:
            seconds = float(retry_after)
        except ValueError:
            try:
                target = parsedate_to_datetime(retry_after)
                seconds = (target.replace(tzinfo=target.tzinfo or UTC) - now).total_seconds()
            except ValueError, TypeError, OverflowError:
                seconds = 0
        if math.isfinite(seconds):
            delay = max(delay, seconds, 0)
    return delay if delay <= configuration.max_backoff else None
