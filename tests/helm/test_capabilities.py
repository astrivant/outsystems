"""
Verify that the actual renderer consumes the selected Kubernetes compatibility coordinate.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from scripts.crds.cli import render
from scripts.schemas.records import Snapshot


def test_renderer_reports_selected_kubernetes_capabilities(tmp_path: Path, schema_snapshot: Snapshot) -> None:
    """
    Observe Helm's capabilities through a real template rather than a self-reported input.

    Args:
        tmp_path (Path): Isolated synthetic chart directory.
        schema_snapshot (Snapshot): Exact selected patch for this matrix coordinate.

    Returns:
        None: The rendered data reports the exact Kubernetes version supplied by the matrix.
    """
    (tmp_path / "templates").mkdir()
    (tmp_path / "Chart.yaml").write_text("apiVersion: v2\nname: capabilities\nversion: 0.0.1\n")
    (tmp_path / "templates/version.yaml").write_text(
        "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: capabilities\ndata:\n"
        "  kubernetes: {{ .Capabilities.KubeVersion.Version | quote }}\n"
    )
    result = yaml.safe_load(render(tmp_path, "default", "capabilities", {}, schema_snapshot.version))
    assert result["data"]["kubernetes"].removeprefix("v") == schema_snapshot.version
