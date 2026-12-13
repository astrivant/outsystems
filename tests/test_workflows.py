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
    pipeline = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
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
    assert set(jobs) == {"verify", "versions", "charts", "recovery", "backup-image", "client"}
    assert "needs" not in jobs["verify"]
    assert "needs" not in jobs["client"]
    assert jobs["client"]["strategy"]["fail-fast"] is False
    assert jobs["client"]["strategy"]["matrix"]["python"] == ["3.14.11", "3.15.2"]
    assert jobs["verify"]["strategy"]["matrix"]["stage"] == ["source", "terraform", "docs", "security"]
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


def test_windows_e2e_uses_real_sql_and_preserves_cleanup_boundary() -> None:
    """
    Keep browser acceptance on native Windows with an owned real SQL fixture.

    Returns:
        None: Every fixture execution has unconditional cleanup and bounded failure evidence.
    """
    pipeline = yaml.safe_load((ROOT / ".github/workflows/stage-frontend.yml").read_text())
    iis = pipeline["jobs"]["iis"]
    assert iis["runs-on"] == "windows-2022"
    assert iis["timeout-minutes"] == 35
    steps = iis["steps"]
    exercise = next(step for step in steps if "Test-EndToEnd.ps1" in step.get("run", ""))
    cleanup = next(step for step in steps if "Stop-Fixture.ps1" in step.get("run", ""))
    assert exercise["shell"] == cleanup["shell"] == "powershell"
    assert '-ClientPython "$env:RUNNER_TEMP/outsystems-client/Scripts/python.exe"' in exercise["run"]
    assert any("pip install ./pkg/outsystems-client" in step.get("run", "") for step in steps)
    assert exercise["timeout-minutes"] == 20
    assert cleanup["if"] == "always()"
    assert steps.index(cleanup) > steps.index(exercise)
    evidence = next(step for step in steps if step.get("with", {}).get("name") == "windows-iis-sql-failure")
    assert evidence["if"] == "failure()"
    assert evidence["with"]["path"] == ".cache/iis-e2e/evidence/"
    assert evidence["with"]["retention-days"] == 1
    assert "secrets" not in iis and "environment" not in iis


def test_native_smoke_has_a_finite_deadline() -> None:
    """
    Keep the two-profile native service probe bounded independently of the SQL installer.

    Returns:
        None: A stalled Windows container operation reaches a finite diagnostic boundary.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/stage-frontend.yml").read_text())
    smoke = next(step for step in workflow["jobs"]["iis"]["steps"] if step.get("name") == "Exercise the Windows service")
    assert 1 <= smoke["timeout-minutes"] <= 7


def test_recovery_jobs_are_independent_and_native() -> None:
    """
    Require native SQL and image acceptance alongside source and schema checks.

    Returns:
        None: Recovery starts from the immutable source with finite standard-runner budgets.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/stage-infrastructure.yml").read_text())
    for name in ("recovery", "backup-image"):
        job = workflow["jobs"][name]
        assert "needs" not in job and job["runs-on"] == "ubuntu-24.04"
        assert 1 <= job["timeout-minutes"] <= 15
    assert workflow["jobs"]["backup-image"]["strategy"]["matrix"]["role"] == ["backup", "load", "api"]
    recovery = workflow["jobs"]["recovery"]["steps"][-1]
    assert "test_native.py --native-sql" in recovery["run"]
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    roles = release["jobs"]["publish"]["strategy"]["matrix"]["include"]
    assert any(role["role"] == "backup" and role["dockerfile"] == "services/backup/Dockerfile" for role in roles)
    assert any(role["role"] == "load" and role["dockerfile"] == "services/load/Dockerfile" for role in roles)


def test_browser_acceptance_stays_off_native_image_critical_path() -> None:
    """
    Share the immutable frontend build without serializing browser and native acceptance.

    Returns:
        None: Browser, IIS and nginx depend only on the source/dist producer.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/stage-frontend.yml").read_text())
    jobs = workflow["jobs"]
    assert all(jobs[name]["needs"] == "verify" for name in ("browser", "iis", "nginx"))
    assert not any("playwright install" in step.get("run", "") for step in jobs["verify"]["steps"])
    assert any(step.get("with", {}).get("name") == "relay-supply-dist" for step in jobs["verify"]["steps"])
    assert any("npm run test:e2e" in step.get("run", "") for step in jobs["browser"]["steps"])


def test_release_uses_the_foundation_delivery_contract() -> None:
    """
    Consume the established encrypted foundation payload at the actual release route.

    Returns:
        None: Publication uses the configured environment and delivered secret name.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    publication = workflow["jobs"]["publish"]
    assert publication["environment"] == "registry-publish"
    authentication = next(step for step in publication["steps"] if step.get("id") == "authentication")
    assert authentication["with"]["service_account"] == "${{ fromJSON(secrets.GKE_LAB_CONFIGURATION).publisher }}"
    assert authentication["with"]["workload_identity_provider"] == (
        "${{ fromJSON(secrets.GKE_LAB_CONFIGURATION).workload_identity_provider }}"
    )
    for step in publication["steps"]:
        if "GKE_LAB_CONFIGURATION" in step.get("env", {}):
            assert step["env"]["GKE_LAB_CONFIGURATION"] == "${{ secrets.GKE_LAB_CONFIGURATION }}"
    assert "signing-admission" in publication["needs"]
