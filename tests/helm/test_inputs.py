"""
Exercise owned chart capacity and HPA contracts using actual Helm renderers.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from scripts.processes import run_tool
from scripts.schemas.records import Snapshot

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "example.invalid/iis@sha256:" + "a" * 64


def test_hpa_schema_properties(tmp_path: Path, schema_snapshot: Snapshot) -> None:
    """
    Run the CPU property engine against one immutable chart fixture with live workloads enabled.

    Args:
        tmp_path (Path): Isolated chart and renderer evidence directory.
        schema_snapshot (Snapshot): Checked strict schema version and upstream revision.

    Returns:
        None: Both selected utilization properties render schema-valid workload resources.
    """
    chart = tmp_path / "chart"
    shutil.copytree(ROOT / "helm/outsystems", chart, ignore=shutil.ignore_patterns("charts"))
    values = yaml.safe_load((chart / "values.yaml").read_text())
    values["workloads"]["enabled"] = True
    values["iis"]["image"] = IMAGE
    (chart / "values.yaml").write_text(yaml.safe_dump(values))
    manifest = yaml.safe_load((chart / "Chart.yaml").read_text())
    assert all(values[item["name"]]["enabled"] is False for item in manifest["dependencies"])
    manifest.pop("dependencies")
    (chart / "Chart.yaml").write_text(yaml.safe_dump(manifest))
    # Disabled dependencies have separate integration gates; the owned manifest remains byte-equivalent.
    original = subprocess.check_output(
        [
            "helm",
            "template",
            "outsystems",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(chart / "values.yaml"),
            "--kube-version",
            schema_snapshot.version,
        ]
    )
    projected = subprocess.check_output(["helm", "template", "outsystems", str(chart), "--kube-version", schema_snapshot.version])
    assert original == projected
    # The single-chart path executor takes its baseline from values.yaml; custom --values selects recursive discovery.
    run_tool(
        [
            str(Path(sys.executable).with_name("hypothesis-helm")),
            "test",
            str(chart),
            "--paths",
            "--match",
            "cpuPercent or memoryPercent",
            "--max-examples",
            "4",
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
            "130",
            "--artifact-dir",
            str(ROOT / ".cache/validation/helm" / schema_snapshot.version / "properties"),
        ],
        timeout=180,
    )


def test_rollout_surge_is_inside_the_sql_connection_budget(tmp_path: Path, schema_snapshot: Snapshot) -> None:
    """
    Reject a ceiling that fits steady state while overcommitting rollout connections.

    Args:
        tmp_path (Path): Isolated render-only override file.
        schema_snapshot (Snapshot): Selected renderer capabilities for this compatibility coordinate.

    Returns:
        None: The actual chart reports the failed SQL capacity invariant.
    """
    overrides = tmp_path / "values.yaml"
    overrides.write_text(yaml.safe_dump({"workloads": {"enabled": True}, "iis": {"image": IMAGE}, "sql": {"connectionBudget": 50}}))
    result = subprocess.run(
        ["helm", "template", "outsystems", str(ROOT / "helm/outsystems"), "-f", str(overrides), "--kube-version", schema_snapshot.version],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "rollout surge" in result.stderr


def test_generator_has_no_private_backend_or_control_plane_egress(schema_snapshot: Snapshot) -> None:
    """
    Inspect actual policies while the synthetic workload is enabled without a public VIP.

    Args:
        schema_snapshot (Snapshot): Selected renderer capabilities for this compatibility coordinate.

    Returns:
        None: Generator egress admits DNS alone and database clients remain scoped.
    """
    manifest = subprocess.check_output(
        [
            "helm",
            "template",
            "outsystems",
            str(ROOT / "helm/outsystems"),
            "--set",
            "workloads.enabled=true",
            "--set",
            "namespaces.includeGenerator=true",
            "--set-string",
            "iis.image=" + IMAGE,
            "--kube-version",
            schema_snapshot.version,
        ],
        text=True,
    )
    policies = [item for item in yaml.safe_load_all(manifest) if item and item["kind"] == "NetworkPolicy"]
    generators = [item for item in policies if item["metadata"]["namespace"] == "demo-load"]
    assert {item["metadata"]["name"] for item in generators} == {"default-deny", "cluster-dns"}
    dns = next(item for item in generators if item["metadata"]["name"] == "cluster-dns")
    assert {item["port"] for rule in dns["spec"]["egress"] for item in rule["ports"]} == {53}
    sql = next(item for item in policies if item["metadata"]["name"] == "sql-clients")
    assert sql["metadata"]["namespace"] == "sql-data"
    assert sql["spec"]["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 1433}]


def test_controller_profile_preserves_the_dedicated_core_class(schema_snapshot: Snapshot) -> None:
    """
    Render the exact locked upstream controllers and inspect their effective scheduling.

    Args:
        schema_snapshot (Snapshot): Selected renderer capabilities for this compatibility coordinate.

    Returns:
        None: Every controller Deployment stays on Linux core capacity with explicit toleration.
    """
    result = subprocess.check_output(
        [
            "helm",
            "template",
            "controllers",
            str(ROOT / "helm/outsystems"),
            "--namespace",
            "platform-system",
            "--values",
            str(ROOT / "helm/outsystems/references/values-controllers.yaml"),
            "--kube-version",
            schema_snapshot.version,
        ],
        text=True,
    )
    resources = [item for item in yaml.safe_load_all(result) if item]
    assert all(item["kind"] != "CustomResourceDefinition" for item in resources)
    deployments = [item for item in resources if item["kind"] == "Deployment"]
    assert len(deployments) == 7
    for item in deployments:
        spec = item["spec"]["template"]["spec"]
        assert spec["nodeSelector"] == {"kubernetes.io/os": "linux", "outsystems.astrivant.com/class": "core"}
        assert {"key": "outsystems.astrivant.com/class", "operator": "Equal", "value": "core", "effect": "NoSchedule"} in spec[
            "tolerations"
        ]


def test_iis_worker_configuration_uses_container_limits(schema_snapshot: Snapshot) -> None:
    """
    Trace the rendered pod limits into the worker configuration and its shared SQL budget.

    Args:
        schema_snapshot (Snapshot): Selected renderer capabilities for this compatibility coordinate.

    Returns:
        None: Both IIS roles derive resource hints from their own container limits.
    """
    manifest = subprocess.check_output(
        [
            "helm",
            "template",
            "outsystems",
            str(ROOT / "helm/outsystems"),
            "--set",
            "workloads.enabled=true",
            "--set-string",
            "iis.image=" + IMAGE,
            "--set-string",
            "iis.resources.limits.cpu=1500m",
            "--set-string",
            "iis.resources.limits.memory=1Gi",
            "--set",
            "iis.connectionPool=7",
            "--kube-version",
            schema_snapshot.version,
        ],
        text=True,
    )
    deployments = [
        item
        for item in yaml.safe_load_all(manifest)
        if item and item["kind"] == "Deployment" and item["metadata"]["name"] in {"iis-read", "iis-write"}
    ]
    assert len(deployments) == 2
    for deployment in deployments:
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        assert container["startupProbe"]["httpGet"]["path"] == "/startupz"
        inputs = {item["name"]: item for item in container["env"]}
        assert container["resources"]["limits"] == {"cpu": "1500m", "memory": "1Gi"}
        assert inputs["IIS_CPU_LIMIT_MILLICORES"]["valueFrom"]["resourceFieldRef"] == {
            "containerName": "iis",
            "resource": "limits.cpu",
            "divisor": "1m",
        }
        assert inputs["IIS_MEMORY_LIMIT_BYTES"]["valueFrom"]["resourceFieldRef"] == {
            "containerName": "iis",
            "resource": "limits.memory",
            "divisor": "1",
        }
        assert inputs["IIS_WORKER_PROCESSES"]["value"] == "auto"
        assert inputs["SQL_POD_CONNECTION_LIMIT"]["value"] == "7"
        assert "SQL_MAX_POOL_SIZE" not in inputs
