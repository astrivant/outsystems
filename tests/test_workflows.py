"""
Exercise synthetic pull-request and tag routes against the committed workflow graph.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_pull_request_has_no_private_publication_or_deployment() -> None:
    """
    Preserve the credential-free PR boundary and required source/chart joins.

    Returns:
        None: PR verification starts both independent stages and Pages stays main-only.
    """
    pipeline = yaml.safe_load((ROOT / ".github/workflows/frontend.yml").read_text())
    jobs = pipeline["jobs"]
    assert set(jobs) == {"verify", "infrastructure", "pages"}
    assert jobs["infrastructure"]["uses"].endswith("stage-infrastructure.yml")
    assert set(jobs["pages"]["needs"]) == {"verify", "infrastructure"}
    assert jobs["pages"]["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    for job in [jobs["verify"], jobs["infrastructure"]]:
        assert "secrets" not in job
        assert "environment" not in job


def test_publication_is_manual_tag_only_and_waits_for_all_gates() -> None:
    """
    Keep registry authority out of branch events and join all release prerequisites.

    Returns:
        None: The manual release has verified tag, frontend and infrastructure dependencies.
    """
    pipeline = yaml.safe_load((ROOT / ".github/workflows/lab-release.yml").read_text())
    events = pipeline.get("on", pipeline.get(True))
    assert set(events) == {"workflow_dispatch"}
    jobs = pipeline["jobs"]
    assert set(jobs["publish"]["needs"]) == {"admission", "verify", "infrastructure", "signing-admission"}
    assert jobs["publish"]["environment"] == "registry-publish"
    assert jobs["publish"]["permissions"] == {"contents": "read", "id-token": "write"}


def test_schema_matrix_preserves_parallel_checks_and_exact_artifact_handoff() -> None:
    """
    Keep metadata discovery off unrelated gates and bind chart workers to one frozen manifest.

    Returns:
        None: Three-minor policy, matrix failure semantics and mandatory artifact flow are present.
    """
    import json

    pipeline = yaml.safe_load((ROOT / ".github/workflows/stage-infrastructure.yml").read_text())
    jobs = pipeline["jobs"]
    assert set(jobs) == {"verify", "versions", "charts"}
    assert "needs" not in jobs["verify"]
    assert jobs["verify"]["strategy"]["matrix"]["stage"] == ["source", "terraform", "docs"]
    assert jobs["charts"]["needs"] == "versions"
    assert jobs["charts"]["strategy"]["fail-fast"] is False
    assert jobs["charts"]["strategy"]["matrix"] == "${{ fromJSON(needs.versions.outputs.matrix) }}"
    assert json.loads((ROOT / ".config/schemas/policy.json").read_text())["minor_count"] == 3
    producer = next(step for step in jobs["versions"]["steps"] if step.get("with", {}).get("name") == "gke-schema-matrix")
    consumer = next(step for step in jobs["charts"]["steps"] if step.get("with", {}).get("name") == "gke-schema-matrix")
    assert producer["with"]["path"] == ".cache/schemas/matrix.json"
    assert producer["with"]["if-no-files-found"] == "error"
    assert consumer["with"]["path"] == ".cache/schemas"
    assert all("secrets" not in job and "environment" not in job for job in jobs.values())
