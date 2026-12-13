"""
Prove fresh-cluster namespace creation has one retained owner and exact configured identities.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("generator", [False, True])
def test_controller_namespace_inventory_is_exact_and_retained(generator: bool) -> None:
    """
    Create only the configured application namespaces and the explicitly admitted load namespace.

    Args:
        generator (bool): Optional load-namespace admission.

    Returns:
        None: Native namespace objects preserve the exact configured names and retention annotation.
    """
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "controllers",
            "helm/outsystems",
            "--namespace",
            "synthetic-core",
            "--set-string",
            "namespaces.iis=synthetic-app",
            "--set-string",
            "namespaces.sql=synthetic-data",
            "--set-string",
            "network.generatorNamespace=synthetic-load",
            "--set",
            f"namespaces.includeGenerator={str(generator).lower()}",
        ],
        cwd=ROOT,
        timeout=60,
    )
    objects = [body for body in yaml.safe_load_all(raw) if body]
    namespaces = [body for body in objects if body["kind"] == "Namespace"]
    expected = {"synthetic-app", "synthetic-data"} | ({"synthetic-load"} if generator else set())
    assert {body["metadata"]["name"] for body in namespaces} == expected
    assert len(namespaces) == len(expected)
    assert all(body["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep" for body in namespaces)


def test_application_release_reuses_the_controller_namespace_owner() -> None:
    """
    Render workloads without competing namespace resources or unadmitted generator policies.

    Returns:
        None: Every namespaced workload targets an application namespace owned by its earlier controller phase.
    """
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "application",
            "helm/outsystems",
            "-f",
            "helm/outsystems/references/values-backing.yaml",
            "--set",
            "namespaces.create=false",
        ],
        cwd=ROOT,
        timeout=60,
    )
    objects = [body for body in yaml.safe_load_all(raw) if body]
    assert all(body["kind"] != "Namespace" for body in objects)
    assert {body["metadata"]["namespace"] for body in objects if "namespace" in body["metadata"]} <= {"iis", "sql-data"}
