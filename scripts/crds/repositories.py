"""
Validate credential-free chart transports shared by source restoration and CRD compilation.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from scripts.crds.exceptions import CompilationError
from scripts.processes import run_tool

PUBLIC_OCI_HOSTS = frozenset({"ghcr.io"})


def repository_transport(repository: str) -> str:
    """
    Admit HTTPS indexes and explicitly reviewed public OCI chart registries.

    Args:
        repository (str): Source-declared chart repository URL.

    Returns:
        str: Validated transport, either https or oci.

    Raises:
        CompilationError: A credential, port, ambiguous path or unreviewed transport is supplied.
    """
    parsed = urlsplit(repository)
    if (
        parsed.scheme not in {"https", "oci"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.netloc != parsed.hostname
        or not re.fullmatch(r"[a-z0-9./_-]*", parsed.path)
        or ".." in parsed.path.split("/")
        or (parsed.scheme == "oci" and (parsed.hostname not in PUBLIC_OCI_HOSTS or not parsed.path.strip("/")))
    ):
        raise CompilationError("Chart repositories require credential-free HTTPS or a reviewed public OCI registry")
    return parsed.scheme


def restore(root: Path) -> None:
    """
    Restore exact chart dependencies while registering only HTTPS indexes with Helm.

    Args:
        root (Path): Existing project checkout containing the declared chart dependency lock.

    Returns:
        None: Helm has restored HTTPS and OCI archives through their native transports.

    Raises:
        CompilationError: Declared repositories or dependency identities are malformed.
    """
    chart = yaml.safe_load((root / "helm/outsystems/Chart.yaml").read_text())
    dependencies = chart.get("dependencies") if isinstance(chart, dict) else None
    if not isinstance(dependencies, list):
        raise CompilationError("The parent chart requires its explicit dependency inventory")
    indexes: list[dict[str, str]] = []
    for item in dependencies:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("repository"), str):
            raise CompilationError("Chart dependencies require named repository transports")
        if repository_transport(item["repository"]) == "https":
            indexes.append({"name": item["name"], "url": item["repository"]})
    cache = root / ".cache/helm"
    cache.mkdir(parents=True, exist_ok=True)
    config = cache / "chart-repositories.yaml"
    config.write_text(yaml.safe_dump({"apiVersion": "v1", "repositories": indexes}))
    flags = ["--repository-config", str(config), "--repository-cache", str(cache / "indexes")]
    logging.info("Restoring pinned chart dependencies: sources=%s indexes=%s", len(dependencies), len(indexes))
    for item in indexes:
        run_tool(["helm", "repo", "add", item["name"], item["url"], "--force-update", *flags], 90)
    run_tool(["helm", "dependency", "build", str(root / "helm/outsystems"), *flags], 180)
