"""
Validate compiled CRD inventories and owned custom resources through the native Go schema engine.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from attrs import frozen
from cattrs import Converter

from scripts.crds.cli import build
from scripts.crds.compiler import digest, mapping
from scripts.crds.records import Receipt
from scripts.processes import run_tool
from scripts.schemas.records import Snapshot

ROOT = Path(__file__).resolve().parents[2]


@frozen
class Compiled:
    """
    Carry the actual compiled bundle and its installed native validation boundary.

    Attributes:
        path (Path): Existing source-bound generation.
        receipt (Receipt): Complete source and served-GVK bindings.
        validator (Path): Module-manager-installed kubeconform executable.
    """

    path: Path
    receipt: Receipt
    validator: Path


@pytest.fixture(scope="module")
def compiled(schema_snapshot: Snapshot) -> Compiled:
    """
    Build the exact pinned sources once for the related integration cases.

    Args:
        schema_snapshot (Snapshot): Selected Kubernetes patch shared by rendering and validation.

    Returns:
        Compiled: Real chart-derived definitions and the native validator prepared by the Helm gate.
    """
    output = build(ROOT, "platform-system", "controllers", schema_snapshot.version)
    relative = output["bundle"]
    assert isinstance(relative, str)
    path = ROOT / relative
    raw = (path / "bundle.json").read_bytes()
    assert output["bundle_sha256"] == digest(raw)
    receipt = Converter(forbid_extra_keys=True).structure(json.loads(raw), Receipt)
    validator = ROOT / ".cache/tools/bin/kubeconform"
    assert validator.is_file(), "Run poetry run python -m scripts.check helm to install the declared native validator"
    return Compiled(path, receipt, validator)


def checked(compiled: Compiled, gvk: str, resource: dict[str, object], schema: Path | None = None) -> tuple[int, dict[str, object]]:
    """
    Evaluate one explicit synthetic resource against its exact served-version schema.

    Args:
        compiled (Compiled): Verified source-bound schema generation.
        gvk (str): Exact API version and kind registry key.
        resource (dict[str, object]): Caller-owned synthetic resource.
        schema (Path | None): Explicit native component schema, otherwise the exact compiled GVK schema.

    Returns:
        tuple[int, dict[str, object]]: Native exit status and machine-readable validation report.
    """
    result = subprocess.run(
        [
            str(compiled.validator),
            "-strict",
            "-summary",
            "-output",
            "json",
            "-schema-location",
            str(schema if schema is not None else compiled.path / compiled.receipt.resource_schemas[gvk]),
        ],
        input=json.dumps(resource),
        text=True,
        capture_output=True,
        timeout=30,
    )
    report: dict[str, object] = json.loads(result.stdout)
    return result.returncode, report


def test_all_compiled_definitions_pass_native_kubernetes_schema_checks(compiled: Compiled, schema_snapshot: Snapshot) -> None:
    """
    Validate every retained CRD object using the declared native Kubernetes schema version.

    Args:
        compiled (Compiled): Exact source-bound bundle.
        schema_snapshot (Snapshot): Frozen strict Kubernetes source shared with chart properties.

    Returns:
        None: Each of the 42 source definitions satisfies the native schema checker.
    """
    assert len(compiled.receipt.charts) == 42
    assert len(compiled.receipt.resource_schemas) == 42
    assert all(part.payload_proxy_bytes <= 768_000 for part in compiled.receipt.charts)
    schema = schema_snapshot.crd_schema
    cache = ROOT / ".cache/schemas/kubeconform"
    cache.mkdir(parents=True, exist_ok=True)
    run_tool(
        [
            str(compiled.validator),
            "-strict",
            "-summary",
            "-schema-location",
            str(schema),
            "-cache",
            str(cache),
            str(compiled.path / "files/crds.yaml"),
        ],
        120,
    )


def test_official_crd_schema_rejects_incorrect_field_types(compiled: Compiled, schema_snapshot: Snapshot) -> None:
    """
    Exercise an independent invalid CRD against the authoritative apiextensions component.

    Args:
        compiled (Compiled): Installed native validator and source-bound generation.
        schema_snapshot (Snapshot): Frozen strict Kubernetes source shared with chart properties.

    Returns:
        None: An integer group fails the upstream string-field contract.
    """
    body: dict[str, object] = {
        "apiVersion": "apiextensions.k8s.io/v1",
        "kind": "CustomResourceDefinition",
        "metadata": {"name": "examples.example.invalid"},
        "spec": {
            "group": 42,
            "names": {"kind": "Example", "plural": "examples"},
            "scope": "Namespaced",
            "versions": [{"name": "v1", "served": True, "storage": True, "schema": {"openAPIV3Schema": {"type": "object"}}}],
        },
    }
    status, report = checked(
        compiled,
        "apiextensions.k8s.io/v1/CustomResourceDefinition",
        body,
        schema_snapshot.crd_schema,
    )
    assert status == 1
    assert report["summary"] == {"valid": 0, "invalid": 1, "errors": 0, "skipped": 0}


def test_upstream_go_regex_is_preserved_and_enforced(compiled: Compiled) -> None:
    """
    Exercise the real pattern that Python's regex-based metaschema checker rejected.

    Args:
        compiled (Compiled): Exact served PrometheusRule schema.

    Returns:
        None: Case-insensitive Go regex accepts the valid strategy and rejects another value.
    """
    for strategy, expected_status in (("ABORT", 0), ("unsupported", 1)):
        body: dict[str, object] = {
            "apiVersion": "monitoring.coreos.com/v1",
            "kind": "PrometheusRule",
            "metadata": {"name": "example-rule"},
            "spec": {
                "groups": [{"name": "example", "partial_response_strategy": strategy, "rules": [{"record": "example:up", "expr": "up"}]}]
            },
        }
        status, report = checked(compiled, "monitoring.coreos.com/v1/PrometheusRule", body)
        assert status == expected_status, report
        assert report["summary"] == {"valid": 1 - expected_status, "invalid": expected_status, "errors": 0, "skipped": 0}


def test_owned_external_secret_resources_match_the_locked_operator(compiled: Compiled) -> None:
    """
    Render the actual vault references and validate their API contracts without real secrets.

    Args:
        compiled (Compiled): Exact served ESO schemas.

    Returns:
        None: Every rendered SecretStore and ExternalSecret satisfies its upstream contract.
    """
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "application",
            str(ROOT / "helm/outsystems"),
            "--set",
            "secrets.enabled=true",
            "--set",
            "secrets.vault=example-vault",
            "--set",
            "secrets.readPasswordRef=Example/read",
            "--set",
            "secrets.writePasswordRef=Example/write",
            "--set",
            "secrets.sqlPasswordRef=Example/sql",
        ],
        timeout=60,
    )
    resources = [item for item in yaml.safe_load_all(raw) if item and item["kind"] in {"ExternalSecret", "SecretStore"}]
    assert len(resources) == 4
    for resource in resources:
        gvk = resource["apiVersion"] + "/" + resource["kind"]
        status, report = checked(compiled, gvk, resource)
        assert status == 0, report


def test_shipped_crds_preserve_locked_validation(compiled: Compiled) -> None:
    """
    Compare every packaged definition against its independently compiled full-schema source.

    Args:
        compiled (Compiled): Exact pinned source and complete definition inventory.

    Returns:
        None: All shipped native CRDs preserve every field except schema description annotations.
    """
    from copy import deepcopy

    from scripts.crds.packaging import compact_schema
    from scripts.crds.parsing import documents

    originals = {
        str(mapping(row["metadata"])["name"]): row for row in map(mapping, documents((compiled.path / "files/crds.yaml").read_bytes()))
    }
    shipped = {path.stem: documents(path.read_bytes())[0] for path in (ROOT / "helm/outsystems/crds").glob("*.yaml")}
    assert shipped.keys() == originals.keys()
    for name, original in originals.items():
        expected = deepcopy(original)
        versions = mapping(expected["spec"])["versions"]
        assert isinstance(versions, list)
        for version in versions:
            assert isinstance(version, dict)
            schema = mapping(version["schema"])
            schema["openAPIV3Schema"] = compact_schema(schema["openAPIV3Schema"])
            version["schema"] = schema
        assert shipped[name] == expected


def test_optional_custom_resources_use_the_locked_served_contracts(compiled: Compiled, tmp_path: Path) -> None:
    """
    Validate actual values-controlled KEDA, monitoring, ESO and sealed-bootstrap resources.

    Args:
        compiled (Compiled): Complete native resource-schema registry.
        tmp_path (Path): Isolated synthetic values input.

    Returns:
        None: Each optional custom resource passes its pinned served schema.
    """
    values = {
        "workloads": {"enabled": True},
        "iis": {"image": "example.invalid/iis@sha256:" + "a" * 64},
        "iisAutoscaling": {
            "mode": "keda",
            "prometheus": {
                "enabled": True,
                "serverAddress": "https://metrics.example.invalid",
                "readQuery": "read_pressure",
                "writeQuery": "write_pressure",
            },
        },
        "monitoring": {"enabled": True, "rules": {"enabled": True}},
        "load": {
            "enabled": True,
            "profile": "strong-read",
            "image": "example.invalid/load@sha256:" + "b" * 64,
            "configurationSecret": "fixture-load",
        },
        "secrets": {
            "enabled": True,
            "vault": "synthetic-vault",
            "readPasswordRef": "read/password",
            "writePasswordRef": "write/password",
            "sqlPasswordRef": "sql/password",
            "bootstrapSealed": {
                "enabled": True,
                "sqlEncryptedData": {"token": "synthetic-ciphertext"},
                "iisEncryptedData": {"token": "synthetic-ciphertext"},
            },
        },
    }
    path = tmp_path / "custom-values.yaml"
    path.write_text(yaml.safe_dump(values))
    raw = subprocess.check_output(["helm", "template", "fixture", str(ROOT / "helm/outsystems"), "-f", str(path)], text=True)
    found: set[str] = set()
    for row in yaml.safe_load_all(raw):
        if not row:
            continue
        gvk = row["apiVersion"] + "/" + row["kind"]
        if gvk in compiled.receipt.resource_schemas:
            found.add(row["kind"])
            status, report = checked(compiled, gvk, row)
            assert status == 0, report
    assert found == {"ScaledObject", "ServiceMonitor", "PodMonitor", "PrometheusRule", "SecretStore", "ExternalSecret", "SealedSecret"}


def test_queued_custom_resources_match_locked_operators(compiled: Compiled) -> None:
    """
    Validate queued KEDA and monitoring manifests against the actual locked operator schemas.

    Args:
        compiled (Compiled): Source-bound validator and full served CRD schemas.

    Returns:
        None: Every queued custom resource satisfies its installed API contract.
    """
    raw = subprocess.check_output(
        [
            "helm",
            "template",
            "application",
            str(ROOT / "helm/outsystems"),
            "-f",
            str(ROOT / "helm/outsystems/references/values-queued.yaml"),
        ],
        timeout=60,
    )
    selected = [
        item
        for item in yaml.safe_load_all(raw)
        if item and item["kind"] in {"ScaledObject", "ServiceMonitor"} and item["metadata"]["name"].startswith("queued-")
    ]
    assert len(selected) == 6
    for resource in selected:
        status, report = checked(compiled, resource["apiVersion"] + "/" + resource["kind"], resource)
        assert status == 0, report
