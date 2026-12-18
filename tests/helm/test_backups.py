"""
Exercise scheduled dumps and explicit restore admission through real Helm renders.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.processes import run_tool
from scripts.schemas.records import Snapshot

ROOT = Path(__file__).resolve().parents[2]


def merge_values(base: dict[str, object], overrides: dict[str, object]) -> dict[str, object]:
    """
    Preserve nested defaults while composing a synthetic Helm profile.

    Args:
        base (dict[str, object]): Caller-owned chart defaults.
        overrides (dict[str, object]): Selected synthetic profile.

    Returns:
        dict[str, object]: New recursively merged mapping; lists and leaves are replaced.
    """
    result = base.copy()
    for key, value in overrides.items():
        previous = result.get(key)
        result[key] = merge_values(previous, value) if isinstance(previous, dict) and isinstance(value, dict) else value
    return result


@pytest.mark.parametrize("network", [True, False])
def test_dump_defaults_and_sql_staging(schema_snapshot: Snapshot, network: bool) -> None:
    """
    Verify the six-hour schedule, keyless identity and shared persistent spool.

    Args:
        schema_snapshot (Snapshot): Selected strict Kubernetes schema coordinate.
        network (bool): Namespace policy admission switch.

    Returns:
        None: SQL and recovery workers share one claim with serialized job admission.
    """
    result = subprocess.check_output(
        [
            "helm",
            "template",
            "application",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(ROOT / "helm/outsystems/references/values-backups.yaml"),
            "--kube-version",
            schema_snapshot.version,
            "--set",
            "network.enabled=" + str(network).lower(),
        ],
        text=True,
    )
    resources = [item for item in yaml.safe_load_all(result) if item]
    policies = {item["metadata"]["name"] for item in resources if item["kind"] == "NetworkPolicy"}
    assert ({"sql-recovery-workers", "sql-recovery-ingress"} <= policies) is network
    cron = next(item for item in resources if item["kind"] == "CronJob")
    assert cron["spec"]["schedule"] == "0 */6 * * *"
    assert cron["spec"]["timeZone"] == "Etc/UTC"
    assert cron["spec"]["concurrencyPolicy"] == "Forbid" and cron["spec"]["suspend"] is False
    pod = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert pod["serviceAccountName"] == "sql-backup"
    assert pod["nodeSelector"]["outsystems.astrivant.com/class"] == "sql-write"
    assert pod["tolerations"][0]["value"] == "sql-write"
    assert pod["volumes"][0]["persistentVolumeClaim"]["claimName"] == "sql-backup-staging"
    sql = next(item for item in resources if item["kind"] == "StatefulSet")
    assert sql["spec"]["template"]["spec"]["volumes"][0]["persistentVolumeClaim"]["claimName"] == "sql-backup-staging"
    inputs = {item["name"]: item for item in pod["containers"][0]["env"]}
    assert inputs["SQL_PASSWORD"]["valueFrom"]["secretKeyRef"] == {"name": "sql-runtime", "key": "sa-password"}
    assert inputs["SQL_TRUST_SERVER_CERTIFICATE"]["value"] == "false"
    # Native objects are validated together with the enabled profile by the strict property runs below.
    assert (
        next(item for item in resources if item["kind"] == "PersistentVolumeClaim")["metadata"]["annotations"]["helm.sh/resource-policy"]
        == "keep"
    )


@pytest.mark.parametrize("setting", ["restore.replaceExisting=false", "restore.writesQuiesced=false", "restore.confirmDatabase=other"])
def test_restore_rejects_missing_admission(setting: str) -> None:
    """
    Reject a destructive job when any explicit target confirmation is absent.

    Args:
        setting (str): One invalid confirmation override.

    Returns:
        None: The restore chart emits a clear failure before creating a Job.
    """
    result = subprocess.run(
        [
            "helm",
            "template",
            "restore",
            str(ROOT / "helm/outsystems-restore"),
            "-f",
            str(ROOT / "helm/outsystems-restore/references/values-property-tests.yaml"),
            "--set",
            setting,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0 and "exact database confirmation" in result.stderr


@pytest.mark.parametrize(
    "chart_name,selection",
    [("outsystems", "backups_suspend or backups_sqlTimeoutSeconds"), ("outsystems-restore", "limits_sqlTimeoutSeconds")],
)
def test_recovery_properties(tmp_path: Path, schema_snapshot: Snapshot, chart_name: str, selection: str) -> None:
    """
    Render generated recovery limits through strict schemas for each supported patch.

    Args:
        tmp_path (Path): Isolated chart projection.
        schema_snapshot (Snapshot): Verified offline native schemas.
        chart_name (str): Dump or manual restore chart.
        selection (str): Explicit bounded property selection.

    Returns:
        None: Generated profiles render valid native resources with visible provenance.
    """
    chart = tmp_path / chart_name
    shutil.copytree(ROOT / "helm" / chart_name, chart, ignore=shutil.ignore_patterns("charts"))
    baseline = yaml.safe_load((chart / "values.yaml").read_text())
    reference = "values-backups.yaml" if chart_name == "outsystems" else "values-property-tests.yaml"
    overrides = yaml.safe_load((chart / "references" / reference).read_text())
    (chart / "values.yaml").write_text(yaml.safe_dump(merge_values(baseline, overrides)))
    manifest = yaml.safe_load((chart / "Chart.yaml").read_text())
    manifest.pop("dependencies", None)
    (chart / "Chart.yaml").write_text(yaml.safe_dump(manifest))
    run_tool(
        [
            str(Path(sys.executable).with_name("hypothesis-helm")),
            "test",
            str(chart),
            "--paths",
            "--match",
            selection,
            "--max-examples",
            "3",
            "--jobs",
            "1",
            "--execution-backend",
            "reference",
            "--strict",
            "--validate-schemas",
            "--schema-cache-dir",
            str(schema_snapshot.cache),
            "--schema-version",
            schema_snapshot.version,
            "--schema-offline",
            "--kube-version",
            schema_snapshot.version,
            "--max-depth",
            "6",
            "--seed",
            "144",
            "--artifact-dir",
            str(ROOT / ".cache/validation/helm" / schema_snapshot.version / chart_name),
        ],
        timeout=180,
    )
