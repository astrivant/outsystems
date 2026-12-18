"""
Transform explicit rendered sources into small Helm charts and versioned JSON Schemas.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
from copy import deepcopy

import yaml
from cattrs import Converter

from scripts.crds.exceptions import CompilationError
from scripts.crds.records import Artifacts, Part, Receipt, RenderedSource

TEMPLATE = b'{{ .Files.Get "files/crds.yaml" }}\n'


def digest(content: bytes) -> str:
    """
    Bind exact artifact bytes to a SHA-256 digest.

    Args:
        content (bytes): Explicit source or output bytes.

    Returns:
        str: Lowercase hexadecimal digest.
    """
    return hashlib.sha256(content).hexdigest()


def encoded(value: object) -> bytes:
    """
    Serialize JSON-domain values in a stable, finite representation.

    Args:
        value (object): JSON-compatible source or generated record.

    Returns:
        bytes: Canonical UTF-8 JSON with one final newline.
    """
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def mapping(value: object) -> dict[str, object]:
    """
    Copy a dynamic upstream object after validating its key domain.

    Args:
        value (object): Decoded schema or resource object.

    Returns:
        dict[str, object]: New outer mapping preserving its upstream values.

    Raises:
        CompilationError: The input is outside the JSON object domain.
    """
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise CompilationError("CRD objects require string-keyed mappings")
    return dict(value)


def identifier(value: object) -> str:
    """
    Validate one upstream identity before using it in a resource binding.

    Args:
        value (object): CRD, group, version or kind identity.

    Returns:
        str: Bounded identifier without filesystem separators.

    Raises:
        CompilationError: The identity is missing or malformed.
    """
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}", value):
        raise CompilationError("CRD identities require bounded names without path separators")
    return value


def payload_proxy(manifest: bytes, license_bytes: bytes, notice: bytes, namespace: str, suffix: str) -> int:
    """
    Measure a minimal chart-plus-manifest payload using Helm's JSON/gzip/base64 storage shape.

    Args:
        manifest (bytes): One complete retained CRD.
        license_bytes (bytes): Upstream license included in the chart.
        notice (bytes): Derived-source and transformation notice.
        namespace (str): Helm release namespace.
        suffix (str): Stable chart and release suffix.

    Returns:
        int: Sizing proxy in encoded bytes; live release metadata remains a deployment check.
    """
    files = {"files/crds.yaml": manifest, "LICENSE": license_bytes, "NOTICE": notice}
    payload = {
        "name": "outsystems-crds-" + suffix,
        "namespace": namespace,
        "version": 1,
        "manifest": manifest.decode(),
        "chart": {
            "metadata": {"apiVersion": "v2", "name": "crd-" + suffix, "version": "0.1.0", "type": "application"},
            "templates": [{"name": "templates/definitions.yaml", "data": base64.b64encode(TEMPLATE).decode()}],
            "files": [{"name": name, "data": base64.b64encode(value).decode()} for name, value in sorted(files.items())],
            "values": {},
        },
    }
    return len(base64.b64encode(gzip.compress(encoded(payload), compresslevel=9, mtime=0)))


def compile_sources(
    sources: tuple[RenderedSource, ...], namespace: str, controller_release: str, source_digest: str, payload_budget: int = 768_000
) -> Artifacts:
    """
    Compile unique CRD owners and all served schema contracts from explicit public inputs.

    Args:
        sources (tuple[RenderedSource, ...]): Verified sources with original license bytes.
        namespace (str): Validated conversion namespace used during rendering.
        controller_release (str): Exact controller release used during rendering.
        source_digest (str): Source lock content digest.
        payload_budget (int): Per-chart encoded release proxy ceiling, below the Kubernetes Secret budget.

    Returns:
        Artifacts: Deterministic new output mappings and their provenance receipt.

    Raises:
        CompilationError: Ownership, schema coverage, context or sizing leaves the supported domain.
    """
    if (
        not sources
        or not 1 <= len(namespace) <= 63
        or not 1 <= len(controller_release) <= 53
        or not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", namespace)
        or not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", controller_release)
        or not re.fullmatch(r"[0-9a-f]{64}", source_digest)
        or type(payload_budget) is not int
        or payload_budget <= 0
    ):
        raise CompilationError("Compilation requires bounded context, source identity and a positive storage budget")
    files: dict[str, bytes] = {}
    schemas: dict[str, str] = {}
    parts: dict[str, Part] = {}
    retained: dict[str, dict[str, object]] = {}
    suffixes: set[str] = set()
    for rendered in sorted(sources, key=lambda item: item.source.name):
        source = rendered.source
        if digest(rendered.license) != source.license_sha256:
            raise CompilationError("Source license differs from its reviewed digest")
        found = 0
        for raw in rendered.documents:
            if not isinstance(raw, dict) or raw.get("kind") != "CustomResourceDefinition":
                continue
            found += 1
            original = mapping(raw)
            if original.get("apiVersion") != "apiextensions.k8s.io/v1":
                raise CompilationError("Only structural v1 CRD sources are supported")
            document = deepcopy(original)
            metadata = mapping(document.get("metadata"))
            name = identifier(metadata.get("name"))
            if name in parts:
                raise CompilationError("A CRD has multiple declared source owners")
            annotations = mapping(metadata.get("annotations") or {})
            annotations["helm.sh/resource-policy"] = "keep"
            metadata["annotations"] = annotations
            document["metadata"] = metadata
            spec = mapping(document.get("spec"))
            names = mapping(spec.get("names"))
            group, kind = identifier(spec.get("group")), identifier(names.get("kind"))
            if name != identifier(names.get("plural")) + "." + group:
                raise CompilationError("CRD resource and API identities disagree")
            versions = spec.get("versions")
            if not isinstance(versions, list) or not versions:
                raise CompilationError("CRDs require explicit version contracts")
            for version_value in versions:
                version = mapping(version_value)
                if type(version.get("served")) is not bool:
                    raise CompilationError("Version admission requires an explicit boolean served flag")
                if version["served"] is False:
                    continue
                api = group + "/" + identifier(version.get("name"))
                gvk = api + "/" + kind
                if gvk in schemas:
                    raise CompilationError("A served API version/kind has multiple definitions")
                schema = mapping(mapping(version.get("schema")).get("openAPIV3Schema"))
                properties = mapping(schema.get("properties") or {})
                properties["apiVersion"] = {**mapping(properties.get("apiVersion") or {}), "const": api}
                properties["kind"] = {**mapping(properties.get("kind") or {}), "const": kind}
                schema["properties"] = properties
                path = "schemas/" + digest(gvk.encode()) + ".json"
                schemas[gvk] = path
                files[path] = encoded(schema)
            manifest = yaml.safe_dump(document, sort_keys=False, width=140).encode()
            suffix = digest(name.encode())[:24]
            if suffix in suffixes:
                raise CompilationError("Derived release suffixes collide; review the source inventory")
            suffixes.add(suffix)
            directory = "charts/" + digest(name.encode())
            notice = (
                f"Derived CRD: {name}\nSource chart: {source.name} {source.version}\n"
                f"Source repository: {source.repository}\nArchive SHA-256: {source.archive_sha256}\n"
                f"License source: {source.license_url}\nChange: add the Helm retention annotation.\n"
            ).encode()
            size = payload_proxy(manifest, rendered.license, notice, namespace, suffix)
            if size > payload_budget:
                raise CompilationError("A CRD chart exceeds the encoded release sizing proxy budget")
            chart = {"apiVersion": "v2", "name": "crd-" + suffix, "version": "0.1.0", "type": "application"}
            files.update(
                {
                    directory + "/Chart.yaml": yaml.safe_dump(chart, sort_keys=False).encode(),
                    directory + "/templates/definitions.yaml": TEMPLATE,
                    directory + "/files/crds.yaml": manifest,
                    directory + "/LICENSE": rendered.license,
                    directory + "/NOTICE": notice,
                }
            )
            parts[name] = Part(name, directory, suffix, digest(manifest), source.name, digest(encoded(original)), size)
            retained[name] = document
        if not found:
            raise CompilationError("Every locked source must supply at least one CRD")
    aggregate = yaml.safe_dump_all([retained[key] for key in sorted(retained)], sort_keys=False, width=140).encode()
    files["files/crds.yaml"] = aggregate
    files["schema-policy.yaml"] = yaml.safe_dump({"strict": True, "resource_schemas": dict(sorted(schemas.items()))}).encode()
    receipt = Receipt(
        1,
        namespace,
        controller_release,
        digest(aggregate),
        source_digest,
        tuple(parts[key] for key in sorted(parts)),
        dict(sorted(schemas.items())),
        {path: digest(content) for path, content in sorted(files.items())},
    )
    files["bundle.json"] = encoded(Converter().unstructure(receipt))
    return Artifacts(receipt, files)
