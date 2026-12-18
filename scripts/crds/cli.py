"""
Resolve source inputs once and materialize checked public CRD compilation outputs.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

from cattrs import Converter
from cattrs.errors import ClassValidationError

from scripts.crds.compiler import compile_sources, digest, encoded, mapping
from scripts.crds.exceptions import CompilationError
from scripts.crds.parsing import documents
from scripts.crds.records import Artifacts, RenderedSource, SourceLock
from scripts.crds.repositories import repository_transport, restore
from scripts.downloads import pinned_bytes
from scripts.tools import load

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def strict_scalar(value: object, target: type[str] | type[int] | type[bool]) -> str | int | bool:
    """
    Preserve JSON scalar types at the source-lock boundary.

    Args:
        value (object): Decoded JSON field.
        target (type[str] | type[int] | type[bool]): Requested cattrs field type.

    Returns:
        str | int | bool: Exact scalar value without coercing strings, numbers or booleans.

    Raises:
        CompilationError: The value is outside its declared scalar domain.
    """
    if not isinstance(value, (str, int, bool)) or type(value) is not target:
        raise CompilationError("Source lock fields require their declared JSON scalar types")
    return target(value)


def source_lock(root: Path) -> tuple[SourceLock, str]:
    """
    Validate exact dependencies and source digests before rendering.

    Args:
        root (Path): Existing project checkout.

    Returns:
        tuple[SourceLock, str]: Structured source lock and its exact content digest.

    Raises:
        CompilationError: Versions, ownership, source domains or dependency hashes disagree.
    """
    content = (root / ".config/crd-sources.lock.json").read_bytes()
    converter = Converter(forbid_extra_keys=True)
    converter.register_structure_hook(str, strict_scalar)
    converter.register_structure_hook(int, strict_scalar)
    converter.register_structure_hook(bool, strict_scalar)
    try:
        lock = converter.structure(json.loads(content), SourceLock)
    except ClassValidationError, json.JSONDecodeError:
        raise CompilationError("Source lock violates its typed JSON contract") from None
    parent = (root / "helm/outsystems/Chart.lock").read_bytes()
    declared = mapping(documents(parent)[0]).get("dependencies")
    if lock.version != 1 or lock.chart_lock_sha256 != digest(parent) or not isinstance(declared, list):
        raise CompilationError("Refresh the reviewed CRD source lock after the parent dependency lock changes")
    actual = sorted((source.name, source.version, source.repository) for source in lock.sources)
    expected = sorted(
        tuple(strict_scalar(item.get(key), str) for key in ("name", "version", "repository")) for item in map(mapping, declared)
    )
    if not actual or actual != expected or len({source.name for source in lock.sources}) != len(lock.sources):
        raise CompilationError("CRD sources must cover each exact chart dependency once")
    for source in lock.sources:
        repository_transport(source.repository)
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,99}", source.name)
            or not re.fullmatch(r"[A-Za-z0-9.+-]{1,100}", source.version)
            or (source.archive_name and not re.fullmatch(r"[A-Za-z0-9.+-]{1,180}\.tgz", source.archive_name))
            or not re.fullmatch(r"[a-f0-9]{64}", source.archive_sha256)
            or not re.fullmatch(r"[a-f0-9]{64}", source.license_sha256)
            or urlsplit(source.license_url).scheme != "https"
            or urlsplit(source.license_url).hostname != "raw.githubusercontent.com"
            or any(
                urlsplit(url).username or urlsplit(url).password or urlsplit(url).query or urlsplit(url).fragment
                for url in (source.repository, source.license_url)
            )
            or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", key) or type(value) is not bool for key, value in source.overrides.items())
        ):
            raise CompilationError("CRD source metadata leaves the reviewed public source domain")
        archive = root / "helm/outsystems/charts" / (source.archive_name or f"{source.name}-{source.version}.tgz")
        if digest(archive.read_bytes()) != source.archive_sha256:
            raise CompilationError("Restore exact locked chart archives before compiling CRDs")
    return lock, digest(content)


def render(archive: Path, namespace: str, release: str, overrides: dict[str, bool], kubernetes_version: str | None) -> bytes:
    """
    Render one chart with explicit source overrides and selected Kubernetes capabilities.

    Args:
        archive (Path): Chart archive or synthetic chart directory.
        namespace (str): Conversion webhook namespace.
        release (str): Controller release identity.
        overrides (dict[str, bool]): Declared boolean dependency controls.
        kubernetes_version (str | None): Exact upstream patch, otherwise Helm's native default.

    Returns:
        bytes: Complete rendered manifests within the compilation budget.

    Raises:
        CompilationError: Capabilities are malformed or rendered output exceeds its byte bound.
    """
    command = ["helm", "template", release, str(archive), "--namespace", namespace, "--include-crds"]
    if kubernetes_version is not None:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", kubernetes_version):
            raise CompilationError("Renderer capabilities require an exact Kubernetes patch")
        command.extend(["--kube-version", kubernetes_version])
    for key, value in sorted(overrides.items()):
        command.extend(["--set", f"{key}={str(value).lower()}"])
    raw = subprocess.check_output(command, timeout=120)
    if len(raw) > 64 * 1024 * 1024:
        raise CompilationError("Public source rendering exceeds the compilation budget")
    return raw


def build(
    root: Path, namespace: str, release: str, kubernetes_version: str | None = None, chart_mode: str | None = None
) -> dict[str, str | int]:
    """
    Render verified archives, compile definitions and write a source-bound artifact generation.

    Renderer failures propagate as CalledProcessError or TimeoutExpired; source I/O
    failures preserve their native exception after bounded retrieval attempts.

    Args:
        root (Path): Existing project checkout containing the reviewed source lock.
        namespace (str): Conversion webhook namespace.
        release (str): Controller release identity shared with Terraform.
        kubernetes_version (str | None): Explicit renderer capabilities for a compatibility coordinate.
        chart_mode (str | None): Explicit write/check of shipped native CRDs, otherwise cache-only compilation.

    Returns:
        dict[str, str | int]: Relative bundle path, manifest/receipt digests and checked definition/schema counts.

    Raises:
        CompilationError: A source, license, renderer or existing generation differs from the admitted inputs.
    """
    lock, lock_digest = source_lock(root)
    LOGGER.info("CRD compilation started: sources=%s", len(lock.sources))
    helm_version = subprocess.check_output(["helm", "version", "--template", "{{.Version}}"], timeout=15).decode().strip()
    if helm_version != load(root).helm:
        raise CompilationError("CRD rendering requires the reviewed native-tools.json Helm toolchain")
    rendered: list[RenderedSource] = []
    license_cache = root / ".cache/crd-licenses"
    license_cache.mkdir(parents=True, exist_ok=True)
    for source in lock.sources:
        cached = license_cache / (source.license_sha256 + ".txt")
        if not cached.exists():
            LOGGER.info("Retrieving pinned public license: source=%s", source.name)
            try:
                cached.write_bytes(pinned_bytes(source.license_url, source.license_sha256, 65_536))
            except ValueError as error:
                raise CompilationError(str(error)) from None
        license_bytes = cached.read_bytes()
        if digest(license_bytes) != source.license_sha256:
            raise CompilationError("Cached public license differs from its reviewed digest")
        archive = root / "helm/outsystems/charts" / (source.archive_name or f"{source.name}-{source.version}.tgz")
        LOGGER.info("Rendering public CRD source: chart=%s version=%s kubernetes=%s", source.name, source.version, kubernetes_version)
        raw = render(archive, namespace, release, source.overrides, kubernetes_version)
        rendered.append(RenderedSource(source, documents(raw), license_bytes))
    artifacts = compile_sources(tuple(rendered), namespace, release, lock_digest)
    if chart_mode is not None:
        from scripts.crds.packaging import chart_files, synchronize_chart

        if chart_mode not in {"write", "check"}:
            raise CompilationError("Native chart projection requires write or check mode")
        synchronize_chart(root / "helm/outsystems", chart_files(artifacts, tuple(rendered)), chart_mode == "check")
        LOGGER.info("Native chart CRDs %s passed: definitions=%s", chart_mode, len(artifacts.receipt.charts))
    # Include compiler and tool identities so derived generations stay separate after source changes.
    package = Path(__file__).parent
    context = {
        "sources": lock_digest,
        "namespace": namespace,
        "controller_release": release,
        "compiler": {path.name: digest(path.read_bytes()) for path in sorted(package.glob("*.py"))},
        "tools": {name: version(name) for name in ("attrs", "cattrs", "PyYAML", "ruamel.yaml")},
        "helm": helm_version,
        "kubernetes_version": kubernetes_version,
    }
    relative = Path(".cache/crd-bundles") / digest(encoded(context))
    destination = root / relative
    write_generation(destination, artifacts)
    LOGGER.info("CRD compilation passed: definitions=%s schemas=%s", len(artifacts.receipt.charts), len(artifacts.receipt.resource_schemas))
    return {
        "bundle": relative.as_posix(),
        "manifest_sha256": artifacts.receipt.manifest_sha256,
        "bundle_sha256": digest(artifacts.files["bundle.json"]),
        "definitions": len(artifacts.receipt.charts),
        "schemas": len(artifacts.receipt.resource_schemas),
    }


def write_generation(destination: Path, artifacts: Artifacts) -> None:
    """
    Resume an owned generation while rejecting changed or unexpected chart inputs.

    Args:
        destination (Path): Compiler-owned output directory.
        artifacts (Artifacts): Fresh deterministic compilation result.

    Returns:
        None: Every output matches its freshly compiled bytes and the exact file inventory.

    Raises:
        CompilationError: Existing content, extra files or symbolic links differ from the owned generation.
    """
    existing = tuple(destination.rglob("*")) if destination.exists() else ()
    if destination.is_symlink() or any(path.is_symlink() for path in existing):
        raise CompilationError("Compiled generations require ordinary owned directories and files")
    actual = {path.relative_to(destination).as_posix() for path in existing if path.is_file()}
    if actual - artifacts.files.keys():
        raise CompilationError("Compiled generation contains unexpected files outside its checked inventory")
    # Compare all known bytes before repairing missing files from an interrupted generation.
    for name, content in artifacts.files.items():
        target = destination / name
        if target.exists() and target.read_bytes() != content:
            raise CompilationError("Existing compiled generation differs from freshly checked source bytes")
    for name, content in artifacts.files.items():
        target = destination / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


def main() -> None:
    """
    Parse explicit conversion context and emit one machine-readable bundle receipt.

    Returns:
        None: A checked generation is available, or the command exits with a failure status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", default="platform-system")
    parser.add_argument("--controller-release", default="controllers")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--restore-dependencies", action="store_true", help="Restore locked public HTTPS and OCI archives before compilation"
    )
    parser.add_argument("--kubernetes-version", help="Exact upstream patch for renderer capabilities")
    native = parser.add_mutually_exclusive_group()
    native.add_argument("--write-chart", action="store_true", help="Write pinned native CRDs into helm/outsystems")
    native.add_argument("--check-chart", action="store_true", help="Require current shipped native CRDs")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.restore_dependencies:
            restore(ROOT)
        result = build(
            ROOT,
            args.namespace,
            args.controller_release,
            args.kubernetes_version,
            "write" if args.write_chart else "check" if args.check_chart else None,
        )
    except CompilationError as error:
        LOGGER.error("CRD compilation failed: %s", error)
        parser.exit(2)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        LOGGER.error(
            "CRD source I/O or renderer failed: kind=%s; check pinned inputs, tool readiness and public source access", type(error).__name__
        )
        parser.exit(2)
    print(json.dumps(result, sort_keys=True))
