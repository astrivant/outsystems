"""
Verify optional queued services, graph routing, resource bounds and SQL admission through Helm.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.schemas.records import Snapshot

ROOT = Path(__file__).resolve().parents[2]


def test_queued_roles_have_owned_runtime_scaling_and_routes(schema_snapshot: Snapshot) -> None:
    """
    Render the complete queued reference at the selected Kubernetes compatibility target.

    Args:
        schema_snapshot (Snapshot): Frozen GKE and upstream schema coordinate.

    Returns:
        None: Each role has isolated selection, lifecycle, metrics, secrets and scaling.
    """
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "example",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(ROOT / "helm/outsystems/references/values-queued.yaml"),
            "--kube-version",
            schema_snapshot.version,
        ],
        text=True,
        timeout=60,
    )
    resources = [row for row in yaml.safe_load_all(raw) if row]
    inventory = {item["name"]: item for item in json.loads((ROOT / "helm/outsystems/files/service-inventory.json").read_text())["services"]}
    for role in ("read", "write", "collector"):
        selected = {row["kind"]: row for row in resources if row.get("metadata", {}).get("name") == "queued-" + role}
        assert {"Deployment", "Service", "ScaledObject", "ServiceMonitor"} <= set(selected)
        pod = selected["Deployment"]["spec"]["template"]["spec"]
        process = pod["containers"][0]
        labels = selected["Deployment"]["spec"]["template"]["metadata"]["labels"]
        logical = labels["app.kubernetes.io/name"]
        assert logical == ("collector" if role == "collector" else "api")
        assert inventory[logical]["class"] == pod["nodeSelector"]["outsystems.astrivant.com/class"]
        assert inventory[logical]["delivery"] == "optional queued chart workload"
        assert labels["app.kubernetes.io/part-of"] == "queued"
        assert process["args"] == (["consumer"] if role == "collector" else ["api"])
        assert process["envFrom"] == [{"secretRef": {"name": "example-" + role + "-runtime"}}]
        assert process["securityContext"]["readOnlyRootFilesystem"] is True
        assert pod["terminationGracePeriodSeconds"] == 90
        assert pod["automountServiceAccountToken"] is False
        assert pod["nodeSelector"]["outsystems.astrivant.com/class"] == "sql-services"
        assert selected["ScaledObject"]["spec"]["scaleTargetRef"]["name"] == "queued-" + role
        assert [item["type"] for item in selected["ScaledObject"]["spec"]["triggers"]] == ["cpu", "memory"]
    route = next(row for row in resources if row["kind"] == "HTTPRoute")
    assert [rule["backendRefs"][0]["name"] for rule in route["spec"]["rules"]] == ["iis-read", "queued-read", "queued-write"]
    assert all("readyz" not in str(rule) and "metrics" not in str(rule) for rule in route["spec"]["rules"])
    boundaries = next(row for row in resources if row["kind"] == "NetworkPolicy" and row["metadata"]["name"] == "queued-boundaries")
    assert {item["ports"][0]["port"] for item in boundaries["spec"]["egress"]} == {1433, 9093, 6379}


@pytest.mark.parametrize(
    "override,diagnostic",
    [
        ("sql.connectionBudget=80", "connection budget"),
        ("queued.collector.replicas=3", "KEDA ceiling"),
        ("queued.write.secret=", "configuration Secret"),
        ("queued.image=example.invalid/api:latest", "/queued/image"),
        ("queued.autoscaling.prometheus.enabled=true", "pressure query"),
    ],
)
def test_queued_rejects_incomplete_or_overcommitted_profiles(override: str, diagnostic: str) -> None:
    """
    Fail before emitting a workload graph whose dependency or resource contract is incomplete.

    Args:
        override (str): One synthetic invalid setting.
        diagnostic (str): Required actionable failure fragment.

    Returns:
        None: The actual Helm renderer rejects the invalid graph.
    """
    result = subprocess.run(
        [
            "helm",
            "template",
            "example",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(ROOT / "helm/outsystems/references/values-queued.yaml"),
            "--set",
            override,
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode != 0 and diagnostic in result.stderr
