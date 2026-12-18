"""
Exercise private plan ownership, immutable review coordinates and exact-plan apply admission.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from scripts.deployment import Prepared, plan_object, prepare, run

if TYPE_CHECKING:
    from typing import BinaryIO


def configuration() -> dict[str, object]:
    """
    Supply synthetic independent foundation bindings for each unit case.

    Returns:
        dict[str, object]: Keyless ownership metadata with reserved synthetic identities.
    """
    return {
        "schema_version": 1,
        "state_bucket": "synthetic-state",
        "state_prefix": "example/lab",
        "cluster": {"project_id": "synthetic-project", "region": "us-central1"},
        "backups": {
            "bucket_name": "synthetic-project-sql-archives",
            "existing_identities": {
                "dumper": "lab-backup@synthetic-project.iam.gserviceaccount.com",
                "restore": "lab-restore@synthetic-project.iam.gserviceaccount.com",
            },
        },
    }


def test_preparation_preserves_inputs_and_foundation_ownership() -> None:
    """
    Derive the exact backend and backup identity contract without mutating caller inputs.

    Returns:
        None: Identity provenance and operator-controlled choices remain separate.
    """
    foundation = configuration()
    supplied = {"platform": {"cluster_name": "synthetic-cluster", "controllers": {"kafka": True}}}
    before = deepcopy((foundation, supplied))
    output = prepare(foundation, supplied, "platform", "controllers")
    assert output.variables["project_id"] == "synthetic-project"
    assert output.variables["backup_configuration"] == foundation["backups"]
    assert output.variables["phase"] == "controllers"
    assert output.prefix == "example/lab"
    assert (foundation, supplied) == before


@pytest.mark.parametrize("field", ["project_id", "region", "enabled", "phase", "backup_configuration", "undeclared"])
def test_workload_choices_cannot_replace_authoritative_bindings(field: str) -> None:
    """
    Reject ownership replacements and undeclared inputs before any provider operation.

    Args:
        field (str): Independently invalid platform variable.

    Returns:
        None: Every override produces a deterministic input diagnostic.
    """
    with pytest.raises(ValueError):
        prepare(configuration(), {"platform": {field: "foreign"}}, "platform", "workloads")


@pytest.mark.parametrize("source, identity", [("../other", "a" * 64), ("a" * 40, "../other"), ("a" * 40, "")])
def test_plan_coordinates_reject_ambiguous_identity(source: str, identity: str) -> None:
    """
    Keep private plan paths inside an exact immutable source and reviewed digest.

    Args:
        source (str): Synthetic source-identity candidate.
        identity (str): Synthetic content-identity candidate.

    Returns:
        None: Traversal and missing review evidence fail before SDK access.
    """
    with pytest.raises(ValueError):
        plan_object(Prepared({}, "synthetic", "example/lab"), source, "cluster", "cluster", identity)


def test_apply_consumes_the_reviewed_plan_and_closes_its_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Exercise exact-plan effects while keeping private values out of public output.

    Args:
        tmp_path (Path): Isolated test-owned plan bytes.
        monkeypatch (pytest.MonkeyPatch): Scoped Terraform process adapter.

    Returns:
        None: Apply receives only the verified plan and every owned SDK client closes.
    """
    content = b"Synthetic exact binary plan"
    identity = hashlib.sha256(content).hexdigest()
    commands: list[list[str]] = []

    def execute(arguments: list[str], timeout: float, child_environment: dict[str, str], output: BinaryIO) -> None:
        """
        Observe the finite native boundary without authenticating or creating resources.

        Args:
            arguments (list[str]): Exact native arguments under review.
            timeout (float): Bounded execution budget.
            child_environment (dict[str, str]): Explicit private runtime context.
            output (BinaryIO): Owned diagnostic sink.

        Returns:
            None: Apply bytes and temporary state-directory ownership are verified.
        """
        assert timeout > 0 and child_environment["TF_DATA_DIR"]
        assert output.writable()
        commands.append(arguments)
        if "apply" in arguments:
            assert Path(arguments[-1]).read_bytes() == content

    monkeypatch.setattr("scripts.deployment.run_tool", execute)
    arguments = argparse.Namespace(action="apply", target="cluster", phase="cluster", source="a" * 40, plan_sha256=identity)
    environment = {
        "DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA": "true",
        "GKE_LAB_CONFIGURATION": json.dumps(configuration()),
        "OUTSYSTEMS_DEPLOYMENT_VARIABLES": json.dumps({"cluster": {"name": "synthetic-cluster"}}),
    }
    with patch("scripts.deployment.storage.Client") as factory:
        client = factory.return_value
        blob = client.bucket.return_value.blob.return_value
        blob.size = len(content)
        blob.metadata = {"source": arguments.source, "sha256": identity}
        blob.generation = 7
        blob.download_as_bytes.return_value = content
        receipt = run(arguments, environment)
        client.close.assert_called_once()
        blob.download_as_bytes.assert_called_once()
        assert blob.download_as_bytes.call_args.kwargs["if_generation_match"] == 7
    assert receipt["plan_sha256"] == identity
    assert len(commands) == 2
    assert "apply" in commands[1] and all("-var-file" not in item for item in commands[1])
    assert list(tmp_path.iterdir()) == []


def test_missing_review_digest_fails_before_sdk_creation() -> None:
    """
    Block apply before credentials or remote access when independent review evidence is absent.

    Returns:
        None: An empty approval digest creates zero storage clients.
    """
    arguments = argparse.Namespace(action="apply", target="cluster", phase="cluster", source="a" * 40, plan_sha256="")
    environment = {
        "DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA": "true",
        "GKE_LAB_CONFIGURATION": json.dumps(configuration()),
        "OUTSYSTEMS_DEPLOYMENT_VARIABLES": json.dumps({"cluster": {}}),
    }
    with patch("scripts.deployment.storage.Client") as factory, pytest.raises(ValueError):
        run(arguments, environment)
    factory.assert_not_called()
