"""
Fetch official apiextensions root contracts omitted by the built-in standalone catalog.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from hypothesis_helm.schemas.kubernetes.conformity import git

from scripts.downloads import pinned_bytes, public_bytes
from scripts.schemas.exceptions import SchemaError
from scripts.schemas.records import NativeSource, Target

LOGGER = logging.getLogger(__name__)
OPENAPI = "/api/openapi-spec/v3/apis__apiextensions.k8s.io__v1_openapi.json"
COMPONENT = "io.k8s.apiextensions-apiserver.pkg.apis.apiextensions.v1.CustomResourceDefinition"


def capture(root: Path, targets: tuple[Target, ...]) -> tuple[NativeSource, ...]:
    """
    Resolve immutable Kubernetes release commits and freeze original source bytes.

    Args:
        root (Path): Existing checkout owning ignored public-source caches.
        targets (tuple[Target, ...]): Exact upstream patches selected from published GKE versions.

    Returns:
        tuple[NativeSource, ...]: Source and license digests for every selected patch.

    Raises:
        SchemaError: A release tag lacks an immutable commit or the root component is absent.
    """
    sources: list[NativeSource] = []
    for target in targets:
        reference = "refs/tags/v" + target.kubernetes
        output = git(root, "ls-remote", "https://github.com/kubernetes/kubernetes.git", reference, reference + "^{}")
        references = dict((ref, identity) for identity, ref in (line.split() for line in output.splitlines()))
        revision = references.get(reference + "^{}", references.get(reference, ""))
        if not re.fullmatch(r"[a-f0-9]{40}", revision):
            raise SchemaError("Selected Kubernetes release lacks an immutable source commit")
        origin = "https://raw.githubusercontent.com/kubernetes/kubernetes/" + revision
        LOGGER.info("Freezing official apiextensions source: version=%s revision=%s", target.kubernetes, revision)
        openapi = public_bytes(origin + OPENAPI, 1_048_576)
        license_bytes = public_bytes(origin + "/LICENSE", 65_536)
        document = json.loads(openapi)
        if COMPONENT not in document.get("components", {}).get("schemas", {}):
            raise SchemaError("Official Kubernetes source omits the required apiextensions root component")
        destination = root / ".cache/schemas/kubernetes" / revision
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "openapi.json").write_bytes(openapi)
        (destination / "LICENSE").write_bytes(license_bytes)
        sources.append(
            NativeSource(target.kubernetes, revision, hashlib.sha256(openapi).hexdigest(), hashlib.sha256(license_bytes).hexdigest())
        )
    return tuple(sources)


def prepare(root: Path, source: NativeSource) -> Path:
    """
    Verify official source bytes and select the CRD root through its unchanged components.

    Args:
        root (Path): Existing checkout with an ignored public-source cache.
        source (NativeSource): Exact frozen commit, patch and content identities.

    Returns:
        Path: Derived CRD schema retaining the full original components beside their license.

    Raises:
        SchemaError: Cached source bytes differ from the frozen size or content identities.
    """
    destination = root / ".cache/schemas/kubernetes" / source.revision
    destination.mkdir(parents=True, exist_ok=True)
    origin = "https://raw.githubusercontent.com/kubernetes/kubernetes/" + source.revision
    for name, suffix, identity, limit in (
        ("openapi.json", OPENAPI, source.openapi_sha256, 1_048_576),
        ("LICENSE", "/LICENSE", source.license_sha256, 65_536),
    ):
        path = destination / name
        if not path.exists():
            path.write_bytes(pinned_bytes(origin + suffix, identity, limit))
        if path.is_symlink() or path.stat().st_size > limit or hashlib.sha256(path.read_bytes()).hexdigest() != identity:
            raise SchemaError("Cached official Kubernetes source differs from the frozen matrix")
    document = json.loads((destination / "openapi.json").read_bytes())
    document["$schema"] = "http://json-schema.org/draft-07/schema#"
    document["$ref"] = "#/components/schemas/" + COMPONENT
    output = destination / "customresourcedefinition.json"
    output.write_text(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    return output
