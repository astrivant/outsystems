"""
Verify an existing protected signer and optionally deliver it to one explicit GitHub environment.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import re
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from hypothesis_helm.execution.runtime.processes import Processes

from scripts import env

if TYPE_CHECKING:
    from collections.abc import Mapping

LOGGER = logging.getLogger(__name__)


def capture(arguments: list[str], environment: Mapping[str, str], content: bytes | None = None) -> bytes:
    """
    Execute a supported native enrollment tool while keeping its private output in memory.

    Args:
        arguments (list[str]): Explicit command arguments excluding secret values.
        environment (Mapping[str, str]): Fresh owner-supplied protected runtime snapshot.
        content (bytes | None): Optional stdin payload for a secret write.

    Returns:
        bytes: Captured tool output for immediate validation.

    Raises:
        ValueError: The tool fails; its sensitive diagnostics stay outside public logs.
    """
    result = Processes().run(
        arguments, input=None if content is None else content.decode(), capture_output=True, env=dict(environment), timeout=60
    )
    if result.returncode:
        raise ValueError(f"Enrollment tool failed: {Path(arguments[0]).name}")
    return result.stdout.encode()


def enroll(repository: str, environment_name: str, key_directory: Path | None, apply: bool, environment: Mapping[str, str]) -> None:
    """
    Reuse one trusted signer without generating keys or replacing an existing different signing identity.

    Args:
        repository (str): Explicit owner/repository destination.
        environment_name (str): Independently protected release environment.
        key_directory (Path | None): Optional existing owner-controlled private runtime parent.
        apply (bool): Explicit delivery authorization; false performs read-only enrollment verification.
        environment (Mapping[str, str]): Existing signer supplied through a protected secret-manager environment.

    Returns:
        None: The signer is verified and optionally delivered; publication stays held.

    Raises:
        ValueError: Identity, fingerprint, protected inputs or existing enrollment disagree.
    """
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", environment_name):
        raise ValueError("Select an explicit repository and protected environment")
    required = ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD", "COSIGN_PUBLIC_KEY_SHA256")
    if any(not environment.get(name) for name in required) or not re.fullmatch(r"[a-f0-9]{64}", environment[required[2]]):
        raise ValueError("Supply COSIGN_PRIVATE_KEY, COSIGN_PASSWORD and an independently trusted COSIGN_PUBLIC_KEY_SHA256")
    if key_directory is not None and (key_directory.is_symlink() or not key_directory.is_dir() or key_directory.stat().st_mode & 0o077):
        raise ValueError("The runtime key directory must already exist with owner-only permissions")
    observed = (
        capture(["gh", "repo", "view", repository, "--json", "nameWithOwner", "--jq", ".nameWithOwner"], environment).decode().strip()
    )
    if observed != repository:
        raise ValueError("The authenticated GitHub destination differs from the selected repository")
    protection = json.loads(capture(["gh", "api", f"repos/{repository}/environments/{environment_name}"], environment))
    branches = protection.get("deployment_branch_policy") or {}
    reviewers = [
        rule for rule in protection.get("protection_rules", []) if rule.get("type") == "required_reviewers" and rule.get("reviewers")
    ]
    routes = json.loads(
        capture(["gh", "api", f"repos/{repository}/environments/{environment_name}/deployment-branch-policies"], environment)
    )
    rules = routes.get("branch_policies", [])
    if (
        branches.get("custom_branch_policies") is not True
        or branches.get("protected_branches") is not False
        or not reviewers
        or len(rules) != 1
        or rules[0].get("name") != "v*"
        or rules[0].get("type") != "tag"
    ):
        raise ValueError("Configure the reviewed tag-only environment and human reviewer before signer enrollment")
    LOGGER.info("Signer enrollment verification started; private runtime material stays temporary")
    with tempfile.TemporaryDirectory(prefix="outsystems-signer-", dir=key_directory) as temporary:
        private = Path(temporary) / "cosign.key"
        private.write_text(environment["COSIGN_PRIVATE_KEY"])
        private.chmod(0o600)
        public = capture(["cosign", "public-key", "--key", str(private)], environment)
        lines = public.decode().strip().splitlines()
        if len(lines) < 3 or lines[0] != "-----BEGIN PUBLIC KEY-----" or lines[-1] != "-----END PUBLIC KEY-----":
            raise ValueError("Cosign returned an unsupported public key encoding")
        der = base64.b64decode("".join(lines[1:-1]), validate=True)
        fingerprint = hashlib.sha256(der).hexdigest()
        if fingerprint != environment["COSIGN_PUBLIC_KEY_SHA256"]:
            raise ValueError("The signer differs from the independently trusted fingerprint")
        variables = json.loads(
            capture(["gh", "variable", "list", "--repo", repository, "--env", environment_name, "--json", "name,value"], environment)
        )
        pins = [item["value"] for item in variables if item["name"] == "COSIGN_PUBLIC_KEY_SHA256"]
        if pins and pins != [fingerprint]:
            raise ValueError("A different signer is already enrolled; use the reviewed managed rotation process")
        present = json.loads(
            capture(["gh", "secret", "list", "--repo", repository, "--env", environment_name, "--json", "name"], environment)
        )
        if not pins and any(item["name"] in {"COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"} for item in present):
            raise ValueError("Existing signing secrets lack an independent pin; reconcile their original identity first")
        if apply:
            # Publish the pin first so partial secret delivery can resume only with the same signer.
            capture(
                [
                    "gh",
                    "variable",
                    "set",
                    "COSIGN_PUBLIC_KEY_SHA256",
                    "--repo",
                    repository,
                    "--env",
                    environment_name,
                    "--body",
                    fingerprint,
                ],
                environment,
            )
            for name in ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
                capture(
                    ["gh", "secret", "set", name, "--repo", repository, "--env", environment_name], environment, environment[name].encode()
                )
    LOGGER.info(
        "Signer enrollment %s; managed generation admission and the signed-release contract remain held",
        "delivered" if apply else "verified",
    )


def interrupt(signum: int, frame: object) -> None:
    """
    Unwind enrollment once while allowing owned process and temporary-key cleanup to finish.

    Args:
        signum (int): Operating-system shutdown signal.
        frame (object): Interrupted frame supplied by the signal runtime.

    Returns:
        None: Control exits through the CLI cancellation boundary.

    Raises:
        KeyboardInterrupt: Cleanup must complete before the process exits.
    """
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise KeyboardInterrupt


def main() -> None:
    """
    Parse explicit enrollment scope and keep verification separate from secret delivery.

    Returns:
        None: Verification or explicit delivery completes without creating a release or key.

    Raises:
        SystemExit: Enrollment fails with redacted diagnostics.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--environment", default="registry-publish")
    parser.add_argument("--key-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.setLevel(logging.DEBUG if args.debug else logging.INFO)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    try:
        enroll(args.repo, args.environment, args.key_dir, args.apply, env)
    except KeyboardInterrupt:
        LOGGER.info("Signer enrollment interrupted; owned process cleanup and temporary-key removal completed")
        raise SystemExit(130) from None
    except ValueError, OSError, subprocess.TimeoutExpired:
        LOGGER.error("Signer enrollment failed; check scope, trusted fingerprint, protected inputs and native tool readiness")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
