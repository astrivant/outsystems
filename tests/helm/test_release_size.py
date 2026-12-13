"""
Measure Helm's actual client-only release serialization with pinned chart dependencies.
"""

from __future__ import annotations

import base64
import gzip
import json
import subprocess
from pathlib import Path

import pytest
from outsystems import env

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("profile", ["definitions", "controllers", "observability"])
def test_native_release_fits_secret_storage(profile: str, tmp_path: Path) -> None:
    """
    Use Helm's official memory storage and fake Kubernetes client to measure complete release bytes.

    Args:
        profile (str): Definition-only or controller release.
        tmp_path (Path): Owned empty driver inventory and serialized release output.

    Returns:
        None: The encoded complete release stays below the 768,000-byte engineering budget.
    """
    memory = tmp_path / "empty-releases.json"
    memory.write_text("[]\n")
    child = dict(
        env, HELM_DRIVER="memory", HELM_MEMORY_DRIVER_DATA=str(memory), KUBECONFIG=str(tmp_path / "empty-kubeconfig"), HELM_NO_PLUGINS="1"
    )
    args = [
        "helm",
        "install",
        "controllers",
        str(ROOT / "helm/outsystems"),
        "--namespace",
        "platform-system",
        "--dry-run=client",
        "--output",
        "json",
    ]
    if profile == "controllers":
        args.extend(["-f", str(ROOT / "helm/outsystems/references/values-controllers.yaml")])
    if profile == "observability":
        args.extend(["-f", str(ROOT / "helm/outsystems/references/values-observability.yaml")])
    raw = subprocess.check_output(args, env=child, stderr=subprocess.PIPE, timeout=60)
    release = json.loads(raw)
    canonical = json.dumps(release, separators=(",", ":")).encode()
    size = len(base64.b64encode(gzip.compress(canonical, mtime=0)))
    assert size < 768000, f"Complete {profile} Helm release exceeds its encoded storage budget: {size}"
