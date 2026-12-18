"""
Verify runtime PID limits and mutually exclusive Kubernetes autoscaler ownership.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.crds.compiler import mapping

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "example.invalid/iis@sha256:" + "a" * 64


def at(value: object, *keys: str) -> object:
    """
    Traverse an explicitly named JSON object path.

    Args:
        value (object): Decoded render node.
        *keys (str): Ordered object keys.

    Returns:
        object: Selected node after checked map traversal.
    """
    for key in keys:
        value = mapping(value)[key]
    return value


def records(value: object) -> list[dict[str, object]]:
    """
    Require a list of object records at a rendered array boundary.

    Args:
        value (object): Decoded array.

    Returns:
        list[dict[str, object]]: Checked records.

    Raises:
        ValueError: The node has another type.
    """
    if not isinstance(value, list):
        raise ValueError("Expected rendered records")
    return [mapping(row) for row in value]


def render(tmp_path: Path, mode: str) -> list[dict[str, object]]:
    """
    Render actual owned workload resources using synthetic immutable inputs.

    Args:
        tmp_path (Path): Isolated values file directory.
        mode (str): Native HPA or KEDA replica ownership.

    Returns:
        list[dict[str, object]]: Complete rendered resources.
    """
    values = {"workloads": {"enabled": True}, "iis": {"image": IMAGE}, "iisAutoscaling": {"mode": mode}, "monitoring": {"enabled": True}}
    path = tmp_path / "values.yaml"
    path.write_text(yaml.safe_dump(values))
    raw = subprocess.check_output(["helm", "template", "fixture", str(ROOT / "helm/outsystems"), "-f", str(path)], text=True)
    return [row for row in yaml.safe_load_all(raw) if row]


@pytest.mark.parametrize("mode", ["hpa", "keda"])
def test_one_replica_controller_and_role_feedback(mode: str, tmp_path: Path) -> None:
    """
    Keep each read/write deployment under one replica owner and its own latency objective.

    Args:
        mode (str): Selected replica controller.
        tmp_path (Path): Isolated render input directory.

    Returns:
        None: PID controls, SQL hard caps, metric selectors and replica bounds remain explicit.
    """
    resources = render(tmp_path, mode)
    autoscalers = [row for row in resources if row["kind"] in {"HorizontalPodAutoscaler", "ScaledObject"}]
    assert len(autoscalers) == 2
    assert all(row["kind"] == ("ScaledObject" if mode == "keda" else "HorizontalPodAutoscaler") for row in autoscalers)
    deployments = [row for row in resources if row["kind"] == "Deployment"]
    assert len(deployments) == 2
    for row in deployments:
        container = records(at(row, "spec", "template", "spec", "containers"))[0]
        environment = {item["name"]: item.get("value") for item in records(container["env"])}
        assert environment["IIS_ADMISSION_MODE"] == "pid"
        assert environment["IIS_ADMISSION_MAXIMUM_STEP"] == "1"
        assert environment["SQL_POD_CONNECTION_LIMIT"] == "8"
        expected = "250" if at(row, "metadata", "name") == "iis-read" else "500"
        assert environment["IIS_ADMISSION_TARGET_MILLISECONDS"] == expected
    monitors = [row for row in resources if row["kind"] == "ServiceMonitor"]
    assert len(monitors) == 2
    services = [row for row in resources if row["kind"] == "Service"]
    for monitor in monitors:
        selector = mapping(at(monitor, "spec", "selector", "matchLabels"))
        assert any(
            all(mapping(at(service, "metadata", "labels")).get(key) == value for key, value in selector.items()) for service in services
        )


@pytest.mark.parametrize("key,value", [("queueLimit", -1), ("intervalSeconds", 0), ("kp", -0.1), ("cpuCeiling", 1.1), ("mode", "unknown")])
def test_pid_input_schema_rejects_unsafe_controls(key: str, value: object, tmp_path: Path) -> None:
    """
    Reject invalid runtime controls before Helm renders a workload.

    Args:
        key (str): Selected control.
        value (object): Invalid independent input.
        tmp_path (Path): Isolated partial values file.

    Returns:
        None: The generated canonical schema rejects the input.
    """
    values = {"iis": {"runtime": {"admission": {key: value}}}}
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(values))
    result = subprocess.run(
        ["helm", "template", "fixture", str(ROOT / "helm/outsystems"), "-f", str(path)], capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert "schema" in result.stderr.lower()
