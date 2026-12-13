"""
Exercise signer enrollment scope, independent trust and explicit secret-write admission.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from scripts.release.enroll import capture, enroll, main

if TYPE_CHECKING:
    from collections.abc import Mapping


def signer() -> tuple[dict[str, str], bytes]:
    """
    Supply synthetic signer-boundary bytes with an independently selected digest.

    Returns:
        tuple[dict[str, str], bytes]: Runtime inputs and mocked native public-key output.
    """
    der = b"Synthetic SPKI wire fixture; crypto belongs to the native Cosign boundary"
    public = b"-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(der) + b"\n-----END PUBLIC KEY-----\n"
    return {
        "COSIGN_PRIVATE_KEY": "synthetic-concealed-key",
        "COSIGN_PASSWORD": "synthetic-password",
        "COSIGN_PUBLIC_KEY_SHA256": hashlib.sha256(der).hexdigest(),
    }, public


def host(monkeypatch: pytest.MonkeyPatch, public: bytes, pin: str = "") -> list[tuple[list[str], bytes | None]]:
    """
    Model read-only host metadata and record every candidate write boundary.

    Args:
        monkeypatch (pytest.MonkeyPatch): Scoped native tool adapter.
        public (bytes): Synthetic public-key output from the Cosign boundary.
        pin (str): Independently retained existing host fingerprint, or empty for initial enrollment.

    Returns:
        list[tuple[list[str], bytes | None]]: Recorded explicit arguments and separate stdin payloads.
    """
    calls: list[tuple[list[str], bytes | None]] = []

    def execute(arguments: list[str], environment: Mapping[str, str], content: bytes | None = None) -> bytes:
        """
        Resolve finite synthetic metadata without reading real credentials or contacting a provider.

        Args:
            arguments (list[str]): Selected tool invocation.
            environment (Mapping[str, str]): Explicit owner-supplied runtime snapshot.
            content (bytes | None): Separate stdin payload for a secret write.

        Returns:
            bytes: Synthetic metadata or acknowledged empty write result.
        """
        assert environment["COSIGN_PRIVATE_KEY"]
        calls.append((arguments, content))
        if arguments[:3] == ["gh", "repo", "view"]:
            return b"example/repository\n"
        if arguments[:2] == ["cosign", "public-key"]:
            key = Path(arguments[-1])
            assert key.read_text() == environment["COSIGN_PRIVATE_KEY"]
            assert key.stat().st_mode & 0o777 == 0o600
            return public
        if arguments[:3] == ["gh", "variable", "list"]:
            return json.dumps([] if not pin else [{"name": "COSIGN_PUBLIC_KEY_SHA256", "value": pin}]).encode()
        if arguments[:3] == ["gh", "secret", "list"]:
            return b"[]"
        if arguments[:2] == ["gh", "api"]:
            if arguments[-1].endswith("deployment-branch-policies"):
                return b'{"branch_policies":[{"name":"v*","type":"tag"}]}'
            return (
                b'{"deployment_branch_policy":{"custom_branch_policies":true,"protected_branches":false},'
                b'"protection_rules":[{"type":"required_reviewers","reviewers":[{"id":123}]}]}'
            )
        assert arguments[:3] in [["gh", "secret", "set"], ["gh", "variable", "set"]]
        return b""

    monkeypatch.setattr("scripts.release.enroll.capture", execute)
    return calls


def test_missing_cli_scope_stops_before_host_access(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Require an explicit repository before any tool or protected key access.

    Args:
        monkeypatch (pytest.MonkeyPatch): Scoped CLI arguments.

    Returns:
        None: Argparse rejects the missing required destination.
    """
    monkeypatch.setattr(sys, "argv", ["enroll"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_invalid_fingerprint_stops_before_native_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Reject malformed independent trust evidence before opening a key file.

    Args:
        monkeypatch (pytest.MonkeyPatch): Scoped recorded host boundary.

    Returns:
        None: The invalid fingerprint results in zero provider or Cosign calls.
    """
    environment, public = signer()
    calls = host(monkeypatch, public)
    environment["COSIGN_PUBLIC_KEY_SHA256"] = "invalid"
    with pytest.raises(ValueError, match="independently trusted"):
        enroll("example/repository", "registry-publish", None, True, environment)
    assert calls == []


def test_changed_existing_signer_is_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Refuse overwriting a differently pinned signer even under explicit delivery.

    Args:
        monkeypatch (pytest.MonkeyPatch): Scoped host contract with another existing pin.

    Returns:
        None: The existing signing identity receives zero writes.
    """
    environment, public = signer()
    calls = host(monkeypatch, public, "f" * 64)
    with pytest.raises(ValueError, match="different signer"):
        enroll("example/repository", "registry-publish", None, True, environment)
    assert all("set" not in arguments for arguments, _ in calls)


@pytest.mark.parametrize("apply", [False, True])
def test_delivery_is_explicit_and_secret_values_use_stdin(apply: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Separate read-only verification from acknowledged, pin-first secret delivery.

    Args:
        apply (bool): Explicit effect selector.
        tmp_path (Path): Owner-only test runtime parent.
        monkeypatch (pytest.MonkeyPatch): Scoped native tool adapter.

    Returns:
        None: Secret bytes use stdin only during apply and temporary keys are removed.
    """
    environment, public = signer()
    calls = host(monkeypatch, public)
    tmp_path.chmod(0o700)
    enroll("example/repository", "registry-publish", tmp_path, apply, environment)
    writes = [(arguments, content) for arguments, content in calls if "set" in arguments]
    assert len(writes) == (3 if apply else 0)
    if apply:
        assert writes[0][0][:3] == ["gh", "variable", "set"]
        assert [content for arguments, content in writes if arguments[:3] == ["gh", "secret", "set"]] == [
            environment["COSIGN_PRIVATE_KEY"].encode(),
            environment["COSIGN_PASSWORD"].encode(),
        ]
    for arguments, _ in calls:
        assert environment["COSIGN_PRIVATE_KEY"] not in arguments
        assert environment["COSIGN_PASSWORD"] not in arguments
    assert list(tmp_path.iterdir()) == []


def test_real_owned_process_preserves_stdin_and_output() -> None:
    """
    Exercise the installed owned-process interface used by the enrollment helper.

    Returns:
        None: A real isolated subprocess receives stdin and exits with captured output.
    """
    content = b"synthetic-input"
    assert capture([sys.executable, "-c", "import sys; print(sys.stdin.read(), end='')"], {}, content) == content
