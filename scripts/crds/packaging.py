"""
Project locked CRDs into native Helm definitions while preserving their validation semantics.
"""

from __future__ import annotations

import base64
import gzip
import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from scripts.crds.compiler import digest, encoded, mapping
from scripts.crds.exceptions import CompilationError
from scripts.crds.parsing import documents

if TYPE_CHECKING:
    from scripts.crds.records import Artifacts, RenderedSource

SCHEMA_MAPS = ("properties", "patternProperties", "definitions", "$defs", "dependentSchemas")
SCHEMA_NODES = ("items", "additionalProperties", "additionalItems", "not", "contains", "if", "then", "else", "propertyNames")
SCHEMA_ARRAYS = ("allOf", "anyOf", "oneOf", "prefixItems")


def compact_schema(value: object) -> object:
    """
    Remove schema description annotations while preserving properties and validation keywords.

    Args:
        value (object): One schema node; boolean schemas pass through unchanged.

    Returns:
        object: New schema with description annotations removed only at schema-node positions.

    Raises:
        CompilationError: The schema lies outside the object/boolean node domain.
    """
    if isinstance(value, bool):
        return value
    if not isinstance(value, dict):
        raise CompilationError("Schema nodes require an object or boolean")
    result = deepcopy(mapping(value))
    if isinstance(result.get("description"), str):
        del result["description"]
    for key in SCHEMA_MAPS:
        if isinstance(result.get(key), dict):
            result[key] = {name: compact_schema(node) for name, node in mapping(result[key]).items()}
    for key in SCHEMA_NODES:
        if isinstance(result.get(key), dict) or isinstance(result.get(key), bool):
            result[key] = compact_schema(result[key])
        elif key == "items":
            sequence = result.get(key)
            if isinstance(sequence, list):
                result[key] = [compact_schema(node) for node in sequence]
    for key in SCHEMA_ARRAYS:
        sequence = result.get(key)
        if isinstance(sequence, list):
            result[key] = [compact_schema(node) for node in sequence]
    return result


def chart_files(artifacts: Artifacts, sources: tuple[RenderedSource, ...], budget: int = 768000) -> dict[str, bytes]:
    """
    Ship native definitions and attribution without storing duplicate full-schema release payloads.

    Args:
        artifacts (Artifacts): Complete original compiler output with retained full schemas.
        sources (tuple[RenderedSource, ...]): Verified source identities and original license bytes.
        budget (int): Encoded chart-file payload proxy ceiling.

    Returns:
        dict[str, bytes]: Chart-relative owned files, including source and transformation provenance.

    Raises:
        CompilationError: Conversion requires runtime templating, ownership differs or the payload exceeds its budget.
    """
    output: dict[str, bytes] = {}
    originals = {part.name: part for part in artifacts.receipt.charts}
    for item in documents(artifacts.files["files/crds.yaml"]):
        document = deepcopy(mapping(item))
        name = str(mapping(document["metadata"])["name"])
        spec = mapping(document["spec"])
        conversion = mapping(spec.get("conversion", {}))
        if conversion.get("strategy") == "Webhook":
            raise CompilationError("Literal chart CRDs require namespace-neutral conversion; retain the compiled bootstrap for webhooks")
        versions = spec["versions"]
        if not isinstance(versions, list) or name not in originals:
            raise CompilationError("Native definitions must match the complete compiled source inventory")
        projected_versions: list[dict[str, object]] = []
        for version in versions:
            node = mapping(version)
            schema = mapping(node["schema"])
            schema["openAPIV3Schema"] = compact_schema(schema["openAPIV3Schema"])
            node["schema"] = schema
            projected_versions.append(node)
        spec["versions"] = projected_versions
        document["spec"] = spec
        output["crds/" + name + ".yaml"] = yaml.safe_dump(document, sort_keys=False, width=140, default_flow_style=False).encode()
    if len(output) != len(originals):
        raise CompilationError("Native chart CRDs require one file per compiled definition")
    for rendered in sources:
        if digest(rendered.license) != rendered.source.license_sha256:
            raise CompilationError("Native CRD license differs from its pinned source")
        output["LICENSES/" + rendered.source.name + "/LICENSE"] = rendered.license
    output["LICENSES/NOTICE"] = (
        b"CRDs derive from the exact chart sources in .config/crd-sources.lock.json.\n"
        b"Schema description annotations are removed to bound Helm release storage.\n"
        b"Validation keywords, fields, defaults, versions and CEL rules are preserved.\n"
        b"Original full schemas and per-definition provenance remain in the compiled bundle.\n"
    )
    provenance = {
        "version": 1,
        "source_lock_sha256": artifacts.receipt.sources_sha256,
        "original_manifest_sha256": artifacts.receipt.manifest_sha256,
        "transformation": "remove-schema-description-annotations-v1",
        "definitions": {part.name: {"source": part.source, "original_sha256": part.original_sha256} for part in artifacts.receipt.charts},
        "artifacts": {name: digest(value) for name, value in sorted(output.items())},
    }
    output["files/crd-provenance.json"] = encoded(provenance)
    payload = {"chart": {"files": [{"name": name, "data": base64.b64encode(value).decode()} for name, value in sorted(output.items())]}}
    size = len(base64.b64encode(gzip.compress(json.dumps(payload, sort_keys=True).encode(), mtime=0)))
    if size > budget:
        raise CompilationError("Native CRD files exceed the encoded chart payload budget")
    return output


def synchronize_chart(chart: Path, files: dict[str, bytes], check: bool) -> None:
    """
    Check or explicitly write only compiler-owned chart definitions, attribution and provenance.

    Args:
        chart (Path): Existing chart directory.
        files (dict[str, bytes]): Pure compiler output with chart-relative paths.
        check (bool): Validate exact committed bytes without mutation.

    Returns:
        None: The complete owned inventory matches the projection.

    Raises:
        CompilationError: Files differ in check mode, symlinks occur or stale owned definitions require review.
    """
    if not (chart / "Chart.yaml").is_file() or chart.is_symlink():
        raise CompilationError("Native CRD output requires an existing ordinary chart")
    existing = {
        path.relative_to(chart).as_posix()
        for folder in (chart / "crds", chart / "LICENSES")
        for path in folder.rglob("*")
        if path.is_file()
    }
    if existing - files.keys():
        raise CompilationError("Review stale native CRD or attribution files before source refresh")
    for name, content in sorted(files.items()):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative.parts[0] not in {"crds", "LICENSES", "files"}:
            raise CompilationError("Native CRD output leaves its owned chart paths")
        path = chart / relative
        if path.is_symlink() or any((chart / parent).is_symlink() for parent in relative.parents):
            raise CompilationError("Native CRD output requires ordinary owned files")
        if check:
            if not path.is_file() or path.read_bytes() != content:
                raise CompilationError("Native chart CRDs are stale; run scripts.crds with --write-chart")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
