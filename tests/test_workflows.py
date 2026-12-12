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
