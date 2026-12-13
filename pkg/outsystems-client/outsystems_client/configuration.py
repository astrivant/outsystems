"""
Resolve client transport inputs once at the application boundary.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from ssl import SSLContext
from types import MappingProxyType

import httpx
from attrs import field, frozen


def endpoint(value: str) -> str:
    """
    Normalize an explicit HTTP origin or mounted API prefix.

    Args:
        value (str): Caller-supplied API URL.

    Returns:
        str: Trailing-slash URL excluding credentials, query and fragment.

    Raises:
        ValueError: The URL is malformed or carries private request parameters.
    """
    try:
        url = httpx.URL(value)
        if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.query or url.fragment:
            raise ValueError("Invalid API URL")
    except httpx.InvalidURL, ValueError:
        raise ValueError("Supply an HTTP API URL with credentials in headers") from None
    return str(url).rstrip("/") + "/"


def headers(value: Mapping[str, str]) -> Mapping[str, str]:
    """
    Freeze a private copy of caller-owned headers.

    Args:
        value (Mapping[str, str]): Optional authorization and application headers.

    Returns:
        Mapping[str, str]: Immutable copied values excluded from configuration representations.
    """
    return MappingProxyType(dict(value))


@frozen
class Configuration:
    """
    Configure pooled calls without mutating the caller's environment or logging.

    Attributes:
        base_url (str): Gateway or mounted API prefix.
        read_url (str | None): Optional direct read-tier override.
        write_url (str | None): Optional direct write-tier override.
        timeout (float): Per-I/O timeout in seconds.
        connections (int): Maximum pooled connections.
        attempts (int): Maximum transport/status attempts per call.
        backoff (float): Initial exponential retry delay.
        max_backoff (float): Largest admitted retry delay, including Retry-After.
        response_bytes (int): Maximum decoded response bytes.
        headers (Mapping[str, str]): Private caller-owned headers copied on construction.
        tls (SSLContext | None): Optional custom trust or mutual-TLS context.
    """

    base_url: str = field(converter=endpoint, repr=False)
    read_url: str | None = field(default=None, repr=False)
    write_url: str | None = field(default=None, repr=False)
    timeout: float = 5
    connections: int = 16
    attempts: int = 3
    backoff: float = 0.1
    max_backoff: float = 2
    response_bytes: int = 1048576
    headers: Mapping[str, str] = field(factory=dict, converter=headers, repr=False)
    tls: SSLContext | None = field(default=None, repr=False)

    def __attrs_post_init__(self) -> None:
        """
        Reject invalid bounds before constructing a connection pool.

        Returns:
            None: Optional endpoints and all finite limits are valid.

        Raises:
            ValueError: An endpoint or execution bound is invalid.
        """
        for value in (self.read_url, self.write_url):
            if value is not None:
                endpoint(value)
        if (
            any(not math.isfinite(value) or value < 0 for value in (self.timeout, self.backoff, self.max_backoff))
            or self.timeout == 0
            or type(self.connections) is not int
            or not 1 <= self.connections <= 1024
            or type(self.attempts) is not int
            or not 1 <= self.attempts <= 10
            or type(self.response_bytes) is not int
            or not 1 <= self.response_bytes <= 16777216
        ):
            raise ValueError("Client execution limits are invalid")

    def url(self, write: bool, path: str) -> str:
        """
        Route only fixed client paths through explicitly configured tiers.

        Args:
            write (bool): Select the write-tier override.
            path (str): Repository-owned relative route.

        Returns:
            str: Configured API URL preserving an optional mount prefix.
        """
        base = (self.write_url if write else self.read_url) or self.base_url
        return endpoint(base) + path

    @classmethod
    def read(cls, source: Mapping[str, str]) -> Configuration:
        """
        Parse the package-owned snapshot with existing IIS fixture fallbacks.

        Args:
            source (Mapping[str, str]): Central process environment snapshot.

        Returns:
            Configuration: Validated endpoints and finite transport limits.
        """
        return cls(
            source.get("OUTSYSTEMS_BASE_URL", source.get("IIS_E2E_GATEWAY_URL", "")),
            source.get("OUTSYSTEMS_READ_URL", source.get("IIS_E2E_READ_URL")),
            source.get("OUTSYSTEMS_WRITE_URL", source.get("IIS_E2E_WRITE_URL")),
            timeout=float(source.get("OUTSYSTEMS_CLIENT_TIMEOUT_SECONDS", "5")),
            connections=int(source.get("OUTSYSTEMS_CLIENT_CONNECTIONS", "16")),
            attempts=int(source.get("OUTSYSTEMS_CLIENT_ATTEMPTS", "3")),
        )
