"""
Check pinned public-source admission and deterministic retry behavior with isolated transports.
"""

from __future__ import annotations

from email.message import Message
from hashlib import sha256
from io import BytesIO
from unittest.mock import call, patch
from urllib.error import HTTPError, URLError

import pytest

from scripts.downloads import pinned_bytes

URL = "https://raw.githubusercontent.com/example/source/v1/LICENSE"
BODY = b"Example public source\n"
DIGEST = sha256(BODY).hexdigest()


def test_transient_sources_retry_with_bounded_backoff() -> None:
    """
    Retry one connection failure and one temporary response before accepting exact bytes.

    Returns:
        None: Three bounded requests and two increasing waits preserve the source digest.
    """
    failures = [URLError("temporary"), HTTPError(URL, 503, "temporary", Message(), None), BytesIO(BODY)]
    with patch("scripts.downloads.urlopen", side_effect=failures) as retrieve, patch("scripts.downloads.time.sleep") as sleep:
        assert pinned_bytes(URL, DIGEST, 128) == BODY
    assert retrieve.call_args_list == [call(URL, timeout=30)] * 3
    assert sleep.call_args_list == [call(1), call(2)]


def test_permanent_responses_stop_immediately() -> None:
    """
    Preserve a permanent response as an actionable source failure.

    Returns:
        None: A denied source performs one request and zero retries.
    """
    with patch("scripts.downloads.urlopen", side_effect=HTTPError(URL, 403, "denied", Message(), None)) as retrieve:
        with patch("scripts.downloads.time.sleep") as sleep, pytest.raises(HTTPError):
            pinned_bytes(URL, DIGEST, 128)
    retrieve.assert_called_once_with(URL, timeout=30)
    sleep.assert_not_called()


@pytest.mark.parametrize("limit,digest,diagnostic", [(1, DIGEST, "size bound"), (128, "a" * 64, "reviewed digest")])
def test_changed_or_oversized_sources_fail_admission(limit: int, digest: str, diagnostic: str) -> None:
    """
    Reject truncated or changed source bytes after one bounded retrieval.

    Args:
        limit (int): Independent source-size bound.
        digest (str): Required source identity.
        diagnostic (str): Specific size or content-identity failure explanation.

    Returns:
        None: Failed content admission leaves callers without accepted output bytes.
    """
    with patch("scripts.downloads.urlopen", return_value=BytesIO(BODY)), pytest.raises(ValueError, match=diagnostic):
        pinned_bytes(URL, digest, limit)


def test_unreviewed_hosts_fail_before_transport() -> None:
    """
    Keep generic or credential-bearing locations outside the pinned source route.

    Returns:
        None: Source admission rejects the host before making a request.
    """
    with patch("scripts.downloads.urlopen") as retrieve, pytest.raises(ValueError, match="source host"):
        pinned_bytes("https://example.invalid/source", DIGEST, 128)
    retrieve.assert_not_called()
