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
    assert set(jobs) == {"verify", "versions", "charts", "recovery", "backup-image", "client", "trivy"}
    assert "needs" not in jobs["verify"]
    assert "needs" not in jobs["client"]
    assert jobs["client"]["strategy"]["fail-fast"] is False
    assert jobs["client"]["strategy"]["matrix"]["python"] == ["3.14.11", "3.15.3"]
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


def test_trivy_retains_full_findings_and_enforces_an_actionable_failure_gate() -> None:
    """
    Preserve complete evidence while blocking fixable high and critical vulnerabilities.

    Returns:
        None: Immutable scanner setup, full reporting, a failing gate and retained evidence agree.
    """
    import re

    action = yaml.safe_load((ROOT / ".github/actions/trivy/action.yml").read_text())
    steps = action["runs"]["steps"]
    install = next(step for step in steps if step.get("uses", "").startswith("aquasecurity/setup-trivy@"))
    scans = [step for step in steps if step.get("uses", "").startswith("aquasecurity/trivy-action@")]
    report, gate = scans
    assert re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", install["with"]["version"])
    assert report["with"]["skip-setup-trivy"] == gate["with"]["skip-setup-trivy"] == "true"
    assert report["with"]["ignore-unfixed"] == "false"
    assert report["with"]["exit-code"] == "0"
    assert report["with"]["severity"] == "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL"
    assert gate["with"]["severity"] == "HIGH,CRITICAL"
    assert gate["with"]["ignore-unfixed"] == "true"
    assert gate["with"]["exit-code"] == "1"
    assert report["with"]["scanners"] == gate["with"]["scanners"] == "vuln"
    assert report["with"]["trivy-config"] == gate["with"]["trivy-config"] == ".config/trivy.yaml"
    for step in steps:
        if "uses" in step:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"])
    evidence = next(step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@"))
    assert evidence["if"] == "always()"
    assert evidence["with"]["path"] == report["with"]["output"]
    assert evidence["with"]["path"].startswith(".cache/")
    assert evidence["with"]["if-no-files-found"] == "error"
    assert evidence["with"]["retention-days"] == 7


def test_trivy_source_and_linux_image_coverage_follow_the_actual_builds() -> None:
    """
    Require independent source scanning and coverage of every maintained Linux image.

    Returns:
        None: Source starts independently and the scanner uses each exact production build tag.
    """
    infrastructure = yaml.safe_load((ROOT / ".github/workflows/stage-infrastructure.yml").read_text())["jobs"]
    source = infrastructure["trivy"]
    assert "needs" not in source
    assert "secrets" not in source and "environment" not in source
    assert source["runs-on"] == "ubuntu-24.04"
    scan = next(step for step in source["steps"] if step.get("uses") == "./.github/actions/trivy")
    assert scan["with"] == {"scan-type": "fs", "report-name": "source"}

    native = infrastructure["backup-image"]
    scan = next(step for step in native["steps"] if step.get("uses") == "./.github/actions/trivy")
    assert scan["with"]["image-ref"] == "outsystems-${{ matrix.role }}:verification"
    assert any('--target production --tag "outsystems-$IMAGE_ROLE:verification"' in step.get("run", "") for step in native["steps"])
    frontend = yaml.safe_load((ROOT / ".github/workflows/stage-frontend.yml").read_text())["jobs"]["nginx"]
    scan = next(step for step in frontend["steps"] if step.get("uses") == "./.github/actions/trivy")
    assert scan["with"]["image-ref"] == "relay-demo:nginx"
    maintained = {
        path.parent.name for path in (ROOT / "services").glob("*/Dockerfile") if "windowsservercore" not in path.read_text().lower()
    }
    assert maintained == {"nginx", *native["strategy"]["matrix"]["role"]}


def test_release_scans_production_bytes_before_registry_authentication() -> None:
    """
    Keep the inspected image immutable between the vulnerability gate and publication.

    Returns:
        None: Build and scan precede authentication; publication tags the existing image.
    """
    import re

    job = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]["publish"]
    steps = job["steps"]
    build = next(step for step in steps if "docker build" in step.get("run", ""))
    scan = next(step for step in steps if step.get("uses") == "./.github/actions/trivy")
    authenticate = next(step for step in steps if step.get("uses", "").startswith("google-github-actions/auth@"))
    publish = next(step for step in steps if "docker push" in step.get("run", ""))
    assert steps.index(build) < steps.index(scan) < steps.index(authenticate) < steps.index(publish)
    assert "--target production" in build["run"]
    assert scan["if"] == "runner.os == 'Linux'"
    assert scan["with"]["image-ref"] == "outsystems-${{ matrix.role }}:release"
    assert 'docker tag "outsystems-$($env:IMAGE_ROLE):release" $target' in publish["run"]
    assert "docker build" not in publish["run"]
    for coordinate in job["strategy"]["matrix"]["include"]:
        dockerfile = (ROOT / coordinate["dockerfile"]).read_text()
        assert re.search(r"^FROM .+ AS production$", dockerfile, re.MULTILINE)


def test_pages_admits_the_current_main_source_before_deployment() -> None:
    """
    Fence superseded main builds immediately before the shared Pages publication step.

    Returns:
        None: The deployment consumes an exact-source admission result inside its serialized job.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/frontend.yml").read_text())
    steps = workflow["jobs"]["pages"]["steps"]
    guard = next(step for step in steps if step.get("id") == "source")
    deployment = next(step for step in steps if step.get("id") == "deployment")
    assert guard["env"]["SOURCE_SHA"] == "${{ github.sha }}"
    assert "repos/$GITHUB_REPOSITORY/commits/main" in guard["run"]
    assert '"$current" == "$SOURCE_SHA"' in guard["run"]
    assert deployment["if"] == "steps.source.outputs.current == 'true'"
    assert steps.index(guard) + 1 == steps.index(deployment)


def test_deployment_is_manual_tag_scoped_and_uses_the_separate_deployer() -> None:
    """
    Preserve cost approval, source validation, protected execution and immutable-plan admission.

    Returns:
        None: Branch events and publisher credentials stay outside cluster deployment.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/lab-deploy.yml").read_text())
    assert set(workflow.get("on", workflow.get(True))) == {"workflow_dispatch"}
    job = workflow["jobs"]["execute"]
    assert job["environment"] == "lab-deploy"
    assert set(job["needs"]) == {"admission", "verify"}
    action_step = next(step for step in job["steps"] if step.get("uses") == "./.github/actions/deployment")
    action = yaml.safe_load((ROOT / ".github/actions/deployment/action.yml").read_text())
    authentication = next(step for step in action["runs"]["steps"] if step.get("uses", "").startswith("google-github-actions/auth@"))
    assert authentication["with"]["service_account"] == "${{ fromJSON(env.GKE_LAB_CONFIGURATION).deployer }}"
    assert authentication["with"]["create_credentials_file"] is True
    assert action_step["env"]["GKE_LAB_CONFIGURATION"] == "${{ secrets.GKE_LAB_CONFIGURATION }}"
    assert action_step["with"]["plan-sha256"] == "${{ inputs.plan-sha256 }}"
    assert job["env"]["DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA"] == "true"
    assert all("upload-artifact" not in step.get("uses", "") for step in job["steps"])


def test_development_images_verify_source_without_starting_services() -> None:
    """
    Keep source-backed image acceptance independent of broker and SQL credentials.

    Returns:
        None: All three image roles use bounded CLI and actual import-origin probes.
    """
    workflow = yaml.safe_load((ROOT / ".github/workflows/stage-infrastructure.yml").read_text())
    job = workflow["jobs"]["backup-image"]
    assert job["strategy"]["matrix"]["role"] == ["backup", "load", "api"]
    command = next(step["run"] for step in job["steps"] if "--target development" in step.get("run", ""))
    assert '"outsystems-$IMAGE_ROLE:development" --help' in command
    assert "-- python /run/check-import.py --expected-root /workspace/pkg" in command
    assert '"outsystems-$IMAGE_ROLE:development"\n' not in command
    assert "--network none" in command
