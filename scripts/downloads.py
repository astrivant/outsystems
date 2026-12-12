"""
Retrieve bounded public source bytes with exact digests and transient-failure backoff.
"""

from __future__ import annotations

import hashlib
import logging
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

LOGGER = logging.getLogger(__name__)


def pinned_bytes(url: str, expected_sha256: str, limit: int) -> bytes:
    """
    Retrieve one public HTTPS source and admit its exact reviewed content.

    Args:
        url (str): Credential-free public source URL supplied by a reviewed lock.
        expected_sha256 (str): Required SHA-256 content digest.
        limit (int): Maximum source bytes admitted into memory.

    Returns:
        bytes: Complete source bytes matching the size and digest contract.

    Raises:
        ValueError: The source domain, content size or digest differs from the contract.
        HTTPError: A permanent response or exhausted transient response prevents retrieval.
        URLError: Transport access remains unavailable after three attempts.
    """
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "raw.githubusercontent.com" or parsed.username or parsed.password or parsed.query:
        raise ValueError("Public pinned downloads require a credential-free reviewed source host")
    if limit <= 0 or len(expected_sha256) != 64 or any(character not in "0123456789abcdef" for character in expected_sha256):
        raise ValueError("Public pinned downloads require a positive bound and SHA-256 digest")
    content = b""
    # Retry transport failures and temporary upstream responses; permanent responses fail immediately.
    for attempt in range(3):
        try:
            with urlopen(url, timeout=30) as response:
                received: object = response.read(limit + 1)
            if not isinstance(received, bytes):
                raise ValueError("Public source response must contain bytes")
            content = received
            break
        except HTTPError as error:
            if error.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                raise
        except URLError:
            if attempt == 2:
                raise
        LOGGER.info("Retrying public source download: host=%s attempt=%s", parsed.hostname, attempt + 2)
        time.sleep(2**attempt)
    if len(content) > limit or hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError("Public source differs from its reviewed size or digest")
    return content
