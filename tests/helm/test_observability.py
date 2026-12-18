"""
Verify provisioned dashboard files, exact custom-resource contracts and independent scaling math.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.crds.compiler import mapping
from scripts.observability.__main__ import check
from scripts.observability.contracts import point
from scripts.observability.native import promtool
from tests.helm.test_pid import IMAGE

ROOT = Path(__file__).resolve().parents[2]


def test_dashboard_sources_are_current_and_cover_every_declared_group() -> None:
    """
    Compare generated SDK-normalized dashboards with the authoritative pool/service inventory.

    Returns:
        None: Every declared group remains visible, including pending deployments.
    """
    check(ROOT, False, False)
    inventory = json.loads((ROOT / "helm/outsystems/files/service-inventory.json").read_text())
    pools = json.loads((ROOT / "terraform/modules/cluster/files/pools.json").read_text())
    assert inventory["node_groups"] == pools
    assert len(inventory["services"]) == 21
    assert len(inventory["profiles"]) == 12
    graph = json.loads((ROOT / "helm/outsystems/files/dashboards/traffic-map.json").read_text())
    panel = graph["panels"][0]
    assert panel["type"] == "nodeGraph" and panel["gridPos"]["w"] == 24
    assert panel["targets"][0]["refId"] == "edges"
    assert '"server-header"' in panel["targets"][0]["expr"]
    assert panel["transformations"][0]["options"]["renamePattern"] == "mainstat"
    assert panel["targets"][1]["refId"] == "nodes"


def test_manual_load_renders_owned_bounded_resources(tmp_path: Path) -> None:
    """
    Render the real Job, mounts, monitors and network paths with synthetic image identities.

    Args:
        tmp_path (Path): Isolated synthetic values.

    Returns:
        None: The manually enabled workload retains ownership, deadlines and metrics access.
    """
    values = {
        "workloads": {"enabled": True},
        "iis": {"image": IMAGE},
        "load": {"enabled": True, "image": IMAGE, "profile": "smoke", "allowWrites": True, "configurationSecret": "fixture-inputs"},
        "monitoring": {"enabled": True, "dashboards": {"enabled": True}, "rules": {"enabled": True}},
    }
    path = tmp_path / "values.yaml"
    path.write_text(yaml.safe_dump(values))
    data = subprocess.check_output(["helm", "template", "fixture", str(ROOT / "helm/outsystems"), "-f", str(path)], text=True)
    rows = [mapping(row) for row in yaml.safe_load_all(data) if row]
    jobs = [row for row in rows if row["kind"] == "Job"]
    assert len(jobs) == 1
    spec = mapping(jobs[0]["spec"])
    assert spec["backoffLimit"] == 0 and spec["activeDeadlineSeconds"] == 900
    pod = mapping(mapping(spec["template"])["spec"])
    assert pod["automountServiceAccountToken"] is False
    assert pod["terminationGracePeriodSeconds"] == 90
    assert {row["kind"] for row in rows} >= {"PodMonitor", "PrometheusRule", "PersistentVolumeClaim"}
    config = next(row for row in rows if row["kind"] == "ConfigMap" and mapping(row["metadata"])["name"] == "outsystems-dashboards")
    assert len(mapping(config["data"])) == 3


@pytest.mark.parametrize("kind,seconds,expected", [("strong", 6, 1.0), ("weak", 16, 0.75)])
def test_scaling_query_math_and_invalid_point_exclusion(tmp_path: Path, kind: str, seconds: int, expected: float) -> None:
    """
    Evaluate T1/Tp and T1/(p*Tp) against independent fixed observations using official Prometheus.

    Args:
        tmp_path (Path): Owned query fixture and result location.
        kind (str): Matched strong or weak experiment geometry.
        seconds (int): Independent capacity-two wall-time observation.
        expected (float): Hand-calculated scaling efficiency.

    Returns:
        None: Paired scaling gives the expected answer and invalid capacity points disappear.
    """

    def labels(capacity: int, instance: str) -> str:
        """
        Create explicit synthetic labels shared by a valid point's gauges.

        Args:
            capacity (int): Capacity coordinate.
            instance (str): Distinct fixture scrape target.

        Returns:
            str: Prometheus label set without real infrastructure names.
        """
        return (
            '{study_id="fixture",profile="strong-read",profile_sha="test",kind="strong",capacity="'
            f"{capacity}"
            '",capacity_unit="replicas",controller="pid",client="async",target_service="iis",'
            'trial="1",stage="measure",instance="'
            f"{instance}"
            '"}'
        )

    inputs = []
    for capacity, elapsed_seconds, valid in [(1, 12, 1), (2, seconds, 1), (4, 1, 0)]:
        for metric, value in [("seconds", elapsed_seconds), ("capacity", capacity), ("valid", valid), ("slo_pass", 1)]:
            inputs.append(
                {
                    "series": "outsystems_benchmark_"
                    + metric
                    + labels(capacity, f"host-{capacity}").replace('kind="strong"', f'kind="{kind}"'),
                    "values": f"{value}+0x3",
                }
            )
    elapsed = point("outsystems_benchmark_seconds", f'kind="{kind}"')
    baseline = point("outsystems_benchmark_seconds", f'kind="{kind}",capacity="1"')
    from scripts.observability.contracts import GROUP

    ratio = f"({baseline}) / on({GROUP}) group_right() ({elapsed})"
    efficiency = f"({ratio}) / ({point('outsystems_benchmark_capacity', f'kind="{kind}"')})" if kind == "strong" else ratio
    # At capacity two the ideal strong-scaling efficiency is one; capacity four is invalid.
    expression = f'sum(({efficiency}) and on(capacity) (outsystems_benchmark_capacity{{capacity="2"}}))'
    import re

    expression = re.sub(r"\$\{[a-z_]+:regex\}", ".*", expression).replace("$__range", "1h")
    fixture = {
        "tests": [
            {
                "interval": "1m",
                "input_series": inputs,
                "promql_expr_test": [{"expr": expression, "eval_time": "2m", "exp_samples": [{"labels": "{}", "value": expected}]}],
            }
        ]
    }
    path = tmp_path / "queries.yaml"
    path.write_text(yaml.safe_dump(fixture))
    subprocess.run([str(promtool(ROOT)), "test", "rules", str(path)], check=True, timeout=60)


def test_traffic_queries_select_owned_evidence_and_preserve_all_nodes(tmp_path: Path) -> None:
    """
    Evaluate duplicate timing sources and complete edge endpoints with official Prometheus.

    Args:
        tmp_path (Path): Isolated independent counter observations.

    Returns:
        None: Forwarded copies stay excluded and every observed endpoint has a graph node.
    """
    import re

    from scripts.observability.contracts import edge_rates
    from scripts.observability.views import traffic_view

    inputs = [
        {
            "series": f'outsystems_edge_seconds_count{{source="{source}",target="{target}",observer="{observer}",stack="fixture"}}',
            "values": f"0+{increment}x3",
        }
        for source, target, observer, increment in [
            ("load", "api", "client-http", 120),
            ("api", "sql-write", "server", 60),
            ("api", "sql-write", "server-header", 6000),
        ]
    ]
    expressions = [
        (f"sum({edge_rates('outsystems_edge_seconds_count', 'cluster,stack,source,target')})", 3),
        ("count(" + traffic_view()[0]["targets"][1]["expr"] + ")", 3),
    ]
    fixture = {
        "tests": [
            {
                "interval": "1m",
                "input_series": inputs,
                "promql_expr_test": [
                    {
                        "expr": re.sub(r"\$\{[a-z_]+:regex\}", ".*", expression).replace("$__rate_interval", "2m"),
                        "eval_time": "2m",
                        "exp_samples": [{"labels": "{}", "value": expected}],
                    }
                    for expression, expected in expressions
                ],
            }
        ]
    }
    path = tmp_path / "traffic.yaml"
    path.write_text(yaml.safe_dump(fixture))
    subprocess.run([str(promtool(ROOT)), "test", "rules", str(path)], check=True, timeout=60)


def test_fixed_trial_profile_preserves_budget_and_rollout_capacity(tmp_path: Path) -> None:
    """
    Render the highest documented read trial without losing SQL or rollout admission bounds.

    Args:
        tmp_path (Path): Synthetic image and Secret overrides.

    Returns:
        None: Four fixed read replicas fit the connection budget with a valid zero-surge rollout.
    """
    values = {
        "iis": {"image": IMAGE, "read": {"replicas": 4, "maxReplicas": 4}},
        "load": {"capacity": 4, "image": IMAGE, "configurationSecret": "fixture-inputs"},
    }
    path = tmp_path / "trial.yaml"
    path.write_text(yaml.safe_dump(values))
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "fixture",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(ROOT / "helm/outsystems/references/values-scaling-read.yaml"),
            "-f",
            str(path),
        ],
        text=True,
    )
    rows = [row for row in yaml.safe_load_all(raw) if row and row["kind"] == "Deployment"]
    assert len(rows) == 2
    for row in rows:
        assert row["spec"]["strategy"]["rollingUpdate"] == {"maxSurge": 0, "maxUnavailable": 1}
    assert next(row for row in rows if row["metadata"]["name"] == "iis-read")["spec"]["replicas"] == 4


def test_resource_service_aliases_match_real_pod_labels(tmp_path: Path) -> None:
    """
    Evaluate SQL and KEDA metadata from their actual chart label shapes.

    Args:
        tmp_path (Path): Isolated metadata-only Prometheus fixture.

    Returns:
        None: Logical names own each pod once, including upstream controller subprocesses.
    """
    inputs = []
    for pod, name in [("sql-0", "sql-writer"), ("keda-0", "keda-operator")]:
        labels = f'namespace="fixture",pod="{pod}",node="fixture-node"'
        inputs.append({"series": f'kube_pod_labels{{{labels},label_app_kubernetes_io_name="{name}"}}', "values": "1+0x3"})
        inputs.append({"series": f"kube_pod_info{{{labels}}}", "values": "1+0x3"})
    fixture = {
        "rule_files": [str(ROOT / "helm/outsystems/files/recording-rules.yaml")],
        "tests": [
            {
                "interval": "1m",
                "input_series": inputs,
                "promql_expr_test": [
                    {
                        "expr": "count by(service)(outsystems:service:pod_info)",
                        "eval_time": "2m",
                        "exp_samples": [{"labels": '{service="keda"}', "value": 1}, {"labels": '{service="sql-write"}', "value": 1}],
                    }
                ],
            }
        ],
    }
    path = tmp_path / "aliases.yaml"
    path.write_text(yaml.safe_dump(fixture))
    subprocess.run([str(promtool(ROOT)), "test", "rules", str(path)], check=True, timeout=60)


def test_missing_capacity_stays_local_to_each_cluster(tmp_path: Path) -> None:
    """
    Keep one cluster's present service from hiding another cluster's missing observation.

    Args:
        tmp_path (Path): Two-cluster metadata fixture.

    Returns:
        None: Both service and node-group coverage retain the missing cluster.
    """
    import re

    from scripts.observability.views import pool_view

    inputs = [
        {"series": f'{metric}{{cluster="{cluster}",{label}}}', "values": "1+0x3"}
        for metric, label in [
            ("outsystems:expected_service:info", 'service="sql-write"'),
            ("outsystems:expected_node_group:info", 'node_group="sql-pool"'),
        ]
        for cluster in ["fixture-a", "fixture-b"]
    ]
    inputs += [
        {"series": 'outsystems:service:pod_info{cluster="fixture-a",service="sql-write"}', "values": "1+0x3"},
        {"series": 'outsystems:node_group:ready{cluster="fixture-a",node_group="sql-pool"}', "values": "1+0x3"},
    ]
    panels, _ = pool_view()
    fixture = {
        "tests": [
            {
                "interval": "1m",
                "input_series": inputs,
                "promql_expr_test": [
                    {
                        "expr": "sum by(cluster)(" + re.sub(r"\$\{[a-z_]+:regex\}", ".*", panels[index]["targets"][0]["expr"]) + ")",
                        "eval_time": "2m",
                        "exp_samples": [{"labels": '{cluster="fixture-b"}', "value": 1}],
                    }
                    for index in [5, 10]
                ],
            }
        ]
    }
    path = tmp_path / "coverage.yaml"
    path.write_text(yaml.safe_dump(fixture))
    subprocess.run([str(promtool(ROOT)), "test", "rules", str(path)], check=True, timeout=60)
