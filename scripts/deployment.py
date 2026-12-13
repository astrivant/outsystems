"""
Plan, retain, review and apply one source-bound workload deployment through protected inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import signal
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING

from attrs import frozen
from google.api_core.exceptions import GoogleAPICallError, PreconditionFailed
from google.api_core.retry import Retry
from google.auth.exceptions import GoogleAuthError
from google.cloud import storage

from scripts import env
from scripts.crds.cli import build
from scripts.crds.exceptions import CompilationError
from scripts.processes import run_tool

if TYPE_CHECKING:
    from collections.abc import Mapping

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
MAX_PLAN_BYTES = 32 * 1024 * 1024


@frozen
class Prepared:
    """
    Carry validated private bindings without logging their content.

    Attributes:
        variables (dict[str, object]): Complete Terraform variable mapping.
        bucket (str): Existing private state bucket.
        prefix (str): Foundation-authorized workload state prefix.
    """

    variables: dict[str, object]
    bucket: str
    prefix: str


def mapping(value: object) -> dict[str, object]:
    """
    Require a JSON object at the protected input boundary.

    Args:
        value (object): Decoded caller-owned JSON value.

    Returns:
        dict[str, object]: A fresh string-keyed mapping.

    Raises:
        ValueError: The supplied value has another shape.
    """
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError("Deployment configuration requires JSON objects")
    return dict(value)


def prepare(configuration: Mapping[str, object], supplied: Mapping[str, object], target: str, phase: str) -> Prepared:
    """
    Merge workload choices with authoritative foundation bindings while rejecting identity overrides.

    Args:
        configuration (Mapping[str, object]): Keyless foundation-delivered protected payload.
        supplied (Mapping[str, object]): Operator-reviewed cluster and platform variable groups.
        target (str): Either cluster or platform.
        phase (str): Ordered platform frontier, or cluster for cluster plans.

    Returns:
        Prepared: Explicit variables and private backend ownership.

    Raises:
        ValueError: A route, variable name or ownership binding is missing or mismatched.
    """
    if target not in {"cluster", "platform"} or phase not in ({"cluster"} if target == "cluster" else {"crds", "controllers", "workloads"}):
        raise ValueError("Select a supported target and its ordered phase")
    cluster = mapping(configuration.get("cluster"))
    selected = mapping(supplied.get(target))
    bucket, prefix = configuration.get("state_bucket"), configuration.get("state_prefix")
    if (
        type(configuration.get("schema_version")) is not int
        or configuration.get("schema_version") != 1
        or not isinstance(bucket, str)
        or not bucket
        or not isinstance(prefix, str)
    ):
        raise ValueError("Deploy and reconcile the current foundation configuration first")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,50}/lab", prefix):
        raise ValueError("State ownership requires the exact foundation workload prefix")
    bindings = cluster if target == "cluster" else {key: cluster[key] for key in ("project_id", "region")}
    if selected.keys() & bindings.keys() or "enabled" in selected or "phase" in selected:
        raise ValueError("Workload variables must preserve foundation bindings and explicit phase admission")
    variables = {**selected, **bindings, "enabled": True}
    if target == "platform":
        if "backup_configuration" in variables:
            raise ValueError("Recovery bucket and cloud identity ownership comes from the foundation")
        variables.update(phase=phase, backup_configuration=mapping(configuration.get("backups")))
    declarations = {
        name
        for path in (ROOT / "terraform/projects/outsystems" / target).glob("*.tf")
        for name in re.findall(r'^variable "([^"]+)"', path.read_text(), flags=re.MULTILINE)
    }
    if variables.keys() - declarations:
        raise ValueError("Deployment variables include an undeclared Terraform input")
    return Prepared(variables, bucket, prefix)


def plan_object(prepared: Prepared, source: str, target: str, phase: str, identity: str) -> str:
    """
    Select one immutable plan coordinate inside the foundation-owned workload prefix.

    Args:
        prepared (Prepared): Protected backend ownership.
        source (str): Exact immutable source commit.
        target (str): Admitted Terraform root.
        phase (str): Admitted deployment frontier.
        identity (str): SHA-256 of the reviewed binary plan.

    Returns:
        str: Private bucket-relative object identity.

    Raises:
        ValueError: A content identity or path coordinate leaves its closed domain.
    """
    if (
        not re.fullmatch(r"[a-f0-9]{40}", source)
        or not re.fullmatch(r"[a-f0-9]{64}", identity)
        or target not in {"cluster", "platform"}
        or phase not in ({"cluster"} if target == "cluster" else {"crds", "controllers", "workloads"})
    ):
        raise ValueError("Plans require exact source and content identities")
    return f"{prepared.prefix}/plans/{source}/{target}/{phase}/{identity}.tfplan"


def retrieve(client: storage.Client, prepared: Prepared, source: str, target: str, phase: str, identity: str) -> bytes:
    """
    Retrieve an exact bounded plan and verify its object generation and source binding.

    Args:
        client (storage.Client): Owned keyless Cloud Storage SDK client.
        prepared (Prepared): Protected backend ownership.
        source (str): Exact immutable source commit.
        target (str): Admitted Terraform root.
        phase (str): Admitted deployment frontier.
        identity (str): Independently reviewed plan SHA-256.

    Returns:
        bytes: Complete immutable verified binary Terraform plan.

    Raises:
        ValueError: The stored object is oversized, differently owned or digest-mismatched.
    """
    blob = client.bucket(prepared.bucket).blob(plan_object(prepared, source, target, phase, identity))
    blob.reload(timeout=30, retry=Retry(deadline=60))
    if not isinstance(blob.size, int) or not 1 <= blob.size <= MAX_PLAN_BYTES or blob.metadata != {"source": source, "sha256": identity}:
        raise ValueError("Stored deployment plan exceeds its size or ownership boundary")
    content = blob.download_as_bytes(if_generation_match=blob.generation, timeout=60, retry=Retry(deadline=60))
    if hashlib.sha256(content).hexdigest() != identity:
        raise ValueError("Stored deployment plan differs from the reviewed digest")
    return content


def run(arguments: argparse.Namespace, environment: Mapping[str, str]) -> dict[str, str]:
    """
    Execute one explicit operation while retaining private plans outside public CI artifacts and logs.

    Args:
        arguments (argparse.Namespace): Parsed action, immutable coordinate and optional digest/output.
        environment (Mapping[str, str]): Central tooling environment snapshot.

    Returns:
        dict[str, str]: Bounded source, action and content-identity receipt.

    Raises:
        ValueError: Protected configuration, telemetry admission or plan identity fails.
    """
    if environment.get("DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA") != "true":
        raise ValueError("Set DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA=true before creating the storage client")
    configuration = mapping(json.loads(environment.get("GKE_LAB_CONFIGURATION", "{}")))
    supplied = mapping(json.loads(environment.get("OUTSYSTEMS_DEPLOYMENT_VARIABLES", "{}")))
    prepared = prepare(configuration, supplied, arguments.target, arguments.phase)
    identity = arguments.plan_sha256
    plan_object(
        prepared, arguments.source, arguments.target, arguments.phase, identity if arguments.action in {"apply", "fetch"} else "0" * 64
    )
    project = prepared.variables.get("project_id")
    if not isinstance(project, str):
        raise ValueError("The deployment project binding is missing")
    LOGGER.info("Deployment started: action=%s target=%s phase=%s", arguments.action, arguments.target, arguments.phase)
    with closing(storage.Client()) as client, tempfile.TemporaryDirectory(prefix="outsystems-deployment-") as temporary:
        runtime = Path(temporary)
        plan = runtime / "reviewed.tfplan"
        if arguments.action in {"apply", "fetch"}:
            plan.write_bytes(retrieve(client, prepared, arguments.source, arguments.target, arguments.phase, identity))
        if arguments.action == "fetch":
            destination = Path(arguments.output)
            # Exclusive creation preserves an existing local review artifact.
            with destination.open("xb") as output:
                destination.chmod(0o600)
                output.write(plan.read_bytes())
        else:
            variables = dict(prepared.variables)
            if arguments.target == "platform":
                names = mapping(variables.get("release_names", {}))
                bundle = build(ROOT, str(variables.get("namespace", "platform-system")), str(names.get("controllers", "controllers")))
                variables.update(
                    crd_bundle_path=str(ROOT / str(bundle["bundle"])),
                    crd_manifest_sha256=bundle["manifest_sha256"],
                    crd_bundle_sha256=bundle["bundle_sha256"],
                )
            values = runtime / "inputs.tfvars.json"
            values.write_text(json.dumps(variables))
            backend = runtime / "backend.json"
            backend.write_text(json.dumps({"bucket": prepared.bucket, "prefix": f"{prepared.prefix}/{arguments.target}"}))
            command = ["terraform", f"-chdir={ROOT / 'terraform/projects/outsystems' / arguments.target}"]
            # Terraform diagnostics and binary plans can contain private bindings; the temp directory owns both.
            child = {**environment, "TF_DATA_DIR": str(runtime / "terraform")}
            with (runtime / "native.log").open("wb") as diagnostics:
                run_tool(
                    [*command, "init", "-input=false", "-lockfile=readonly", f"-backend-config={backend}"], 180, child, output=diagnostics
                )
                if arguments.action == "plan":
                    plan_object(prepared, arguments.source, arguments.target, arguments.phase, "0" * 64)
                    run_tool(
                        [*command, "plan", "-input=false", "-lock-timeout=60s", f"-var-file={values}", f"-out={plan}"],
                        900,
                        child,
                        output=diagnostics,
                    )
                    content = plan.read_bytes()
                    if not 1 <= len(content) <= MAX_PLAN_BYTES:
                        raise ValueError("Generated deployment plan exceeds its bounded storage contract")
                    identity = hashlib.sha256(content).hexdigest()
                    blob = client.bucket(prepared.bucket).blob(
                        plan_object(prepared, arguments.source, arguments.target, arguments.phase, identity)
                    )
                    blob.metadata = {"source": arguments.source, "sha256": identity}
                    try:
                        blob.upload_from_string(
                            content, content_type="application/octet-stream", if_generation_match=0, timeout=60, retry=Retry(deadline=60)
                        )
                    except PreconditionFailed:
                        if retrieve(client, prepared, arguments.source, arguments.target, arguments.phase, identity) != content:
                            raise ValueError("An existing plan object has different content") from None
                else:
                    run_tool([*command, "apply", "-input=false", "-lock-timeout=60s", str(plan)], 1800, child, output=diagnostics)
    LOGGER.info("Deployment completed: action=%s target=%s phase=%s", arguments.action, arguments.target, arguments.phase)
    return {"action": arguments.action, "source": arguments.source, "plan_sha256": identity}


def masks(environment: Mapping[str, str]) -> tuple[str, ...]:
    """
    Escape distinct protected string bindings for GitHub's masking command protocol.

    Malformed protected JSON propagates its ValueError to the CLI error boundary.

    Args:
        environment (Mapping[str, str]): Central runtime snapshot containing both protected JSON inputs.

    Returns:
        tuple[str, ...]: Stable escaped strings for GitHub command processing, excluding short common values.

    """
    values: set[str] = set()

    def visit(value: object) -> None:
        """
        Traverse parsed JSON without emitting values or retaining caller-owned objects.

        Args:
            value (object): One JSON subtree.

        Returns:
            None: Eligible string leaves join the bounded output set.
        """
        if isinstance(value, str) and len(value) >= 3:
            values.add(value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    for name in ("GKE_LAB_CONFIGURATION", "OUTSYSTEMS_DEPLOYMENT_VARIABLES"):
        visit(mapping(json.loads(environment.get(name, ""))))
    return tuple(sorted(values))


def interrupt(signum: int, frame: object) -> None:
    """
    Convert SIGTERM into cooperative unwinding of owned tools and private runtime files.

    Args:
        signum (int): Operating-system signal number.
        frame (object): Interrupted Python frame supplied by the signal runtime.

    Returns:
        None: Control exits through KeyboardInterrupt.

    Raises:
        KeyboardInterrupt: Owned process cleanup and client closure must run.
    """
    raise KeyboardInterrupt


def main() -> None:
    """
    Expose bounded plan, fetch and exact-plan apply entrypoints with redacted error reporting.

    Returns:
        None: A machine-readable receipt is printed after successful completion.

    Raises:
        SystemExit: Input, provider or interrupt handling terminates the operation.
        ValueError: Host-only masking admission fails and is translated by the CLI boundary.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("mask", "plan", "fetch", "apply"))
    parser.add_argument("--target", choices=("cluster", "platform"), default="cluster")
    parser.add_argument("--phase", choices=("cluster", "crds", "controllers", "workloads"), default="cluster")
    parser.add_argument("--source", default="")
    parser.add_argument("--plan-sha256", default="")
    parser.add_argument("--output", default="reviewed.tfplan")
    parser.add_argument("--debug", action="store_true")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.setLevel(logging.DEBUG if arguments.debug else logging.INFO)

    signal.signal(signal.SIGTERM, interrupt)
    try:
        if arguments.action == "mask":
            if env.get("GITHUB_ACTIONS") != "true":
                raise ValueError("Mask commands require the GitHub Actions command processor")
            LOGGER.info("Protected deployment binding masking started")
            for value in masks(env):
                print(f"::add-mask::{value}")
            LOGGER.info("Protected deployment binding masking completed")
            return
        result = run(arguments, env)
    except KeyboardInterrupt:
        LOGGER.info("Deployment interrupted; owned processes and private runtime files were closed")
        raise SystemExit(130) from None
    except (
        ValueError,
        OSError,
        GoogleAPICallError,
        GoogleAuthError,
        CompilationError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
    ) as error:
        # Provider exception text can include private resource identifiers and credential paths.
        LOGGER.error("Deployment failed: type=%s; private native diagnostics cleared with temporary runtime files", type(error).__name__)
        raise SystemExit(1) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
