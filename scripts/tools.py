"""
Resolve declared native tooling and install the public schema validator through Go.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from attrs import frozen
from cattrs import Converter

from scripts import env
from scripts.downloads import pinned_bytes
from scripts.processes import run_tool

LOGGER = logging.getLogger(__name__)


@frozen
class Tools:
    """
    Name the single source of native verification versions.

    Attributes:
        go (str): Explicit Go toolchain version used by the module package manager.
        helm (str): CRD renderer version.
        kubeconform (str): Native Kubernetes/Go-regex validator module version.
        kubernetes_schema (str): Built-in resource schema version.
        kubernetes_openapi_sha256 (str): Exact upstream apiextensions OpenAPI document digest.
        kubernetes_license_sha256 (str): Original Kubernetes license digest.
    """

    go: str
    helm: str
    kubeconform: str
    kubernetes_schema: str
    kubernetes_openapi_sha256: str
    kubernetes_license_sha256: str


def load(root: Path) -> Tools:
    """
    Read the project-owned native tool versions at the command boundary.

    Args:
        root (Path): Existing checkout containing native-tools.json.

    Returns:
        Tools: Bounded semantic versions without implicit latest selection.

    Raises:
        ValueError: A declared tool version is malformed.
    """
    tools = Converter(forbid_extra_keys=True).structure(json.loads((root / ".config/native-tools.json").read_bytes()), Tools)
    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", tools.go)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.helm)
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tools.kubeconform)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", tools.kubernetes_schema)
        or not re.fullmatch(r"[a-f0-9]{64}", tools.kubernetes_openapi_sha256)
        or not re.fullmatch(r"[a-f0-9]{64}", tools.kubernetes_license_sha256)
    ):
        raise ValueError("Native tools require explicit stable semantic versions")
    return tools


def kubeconform(root: Path, tools: Tools) -> Path:
    """
    Build the pinned public validator through Go's checksum-verified module installer.

    Args:
        root (Path): Existing checkout owning ignored build and module caches.
        tools (Tools): Exact toolchain and validator versions.

    Returns:
        Path: Freshly installed local validator executable.
    """
    destination = root / ".cache/tools/bin"
    destination.mkdir(parents=True, exist_ok=True)
    child = {
        **env,
        "GOBIN": str(destination),
        "GOMODCACHE": str(root / ".cache/go/modules"),
        "GOCACHE": str(root / ".cache/go/build"),
        "GOTOOLCHAIN": "go" + tools.go,
        "GOSUMDB": "sum.golang.org",
        "GONOSUMDB": "",
    }
    LOGGER.info("Installing pinned native schema validator: version=%s toolchain=%s", tools.kubeconform, tools.go)
    run_tool(["go", "install", "-trimpath", "github.com/yannh/kubeconform/cmd/kubeconform@" + tools.kubeconform], 240, child)
    return destination / "kubeconform"


def apiextensions_schema(root: Path, tools: Tools) -> Path:
    """
    Bind CRD field validation to Kubernetes' exact apiextensions OpenAPI components.

    Args:
        root (Path): Existing checkout owning the ignored public source cache.
        tools (Tools): Exact Kubernetes version and reviewed upstream content digests.

    Returns:
        Path: Derived schema retaining the complete upstream components and license.

    Raises:
        ValueError: A cached or downloaded public source differs from its checked identity.
    """
    directory = root / ".cache/kubeconform-schemas" / tools.kubernetes_openapi_sha256
    directory.mkdir(parents=True, exist_ok=True)
    origin = f"https://raw.githubusercontent.com/kubernetes/kubernetes/v{tools.kubernetes_schema}"
    identities = (
        ("openapi.json", "/api/openapi-spec/v3/apis__apiextensions.k8s.io__v1_openapi.json", tools.kubernetes_openapi_sha256, 1_048_576),
        ("LICENSE", "/LICENSE", tools.kubernetes_license_sha256, 65_536),
    )
    for name, suffix, expected, limit in identities:
        target = directory / name
        if not target.exists():
            LOGGER.info("Retrieving pinned Kubernetes source: file=%s version=%s", name, tools.kubernetes_schema)
            target.write_bytes(pinned_bytes(origin + suffix, expected, limit))
        content = target.read_bytes()
        if len(content) > limit or hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("Cached Kubernetes source differs from its reviewed size or digest")
    # Select the published component through a local reference, preserving every upstream field.
    document = json.loads((directory / "openapi.json").read_bytes())
    document["$schema"] = "http://json-schema.org/draft-07/schema#"
    document["$ref"] = "#/components/schemas/io.k8s.apiextensions-apiserver.pkg.apis.apiextensions.v1.CustomResourceDefinition"
    target = directory / "customresourcedefinition.json"
    target.write_text(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    (directory / "NOTICE").write_text(
        f"Kubernetes {tools.kubernetes_schema} apiextensions OpenAPI, Apache-2.0.\n"
        f"Source: {origin}/api/openapi-spec/v3/apis__apiextensions.k8s.io__v1_openapi.json\n"
        f"SHA-256: {tools.kubernetes_openapi_sha256}\n"
        "Changes: select the CRD component with a local $ref and declare JSON Schema draft 7.\n"
    )
    return target


def main() -> None:
    """
    Export validated public tool versions, optionally to the provider's command file.

    Returns:
        None: Versions reach stdout and an explicitly requested GitHub output file.
    """
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-output", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("Native tool version lookup started")
    root = Path(__file__).resolve().parents[1]
    tools = load(root)
    values = Converter().unstructure(tools)
    if args.github_output:
        command_file = env.get("GITHUB_OUTPUT")
        if not command_file:
            parser.error("--github-output requires the GitHub-provided GITHUB_OUTPUT file")
        with Path(command_file).open("a") as output:
            output.writelines(f"{key}={value}\n" for key, value in values.items())
    print(json.dumps(values, sort_keys=True))
    LOGGER.info("Native tool version lookup passed")


if __name__ == "__main__":
    main()
