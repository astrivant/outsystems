"""
Reuse Hypothesis Helm sparse retrieval and verify cached bytes against the frozen Git tree.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path

from hypothesis_helm.schemas.kubernetes.conformity import git
from hypothesis_helm.schemas.kubernetes.conformity import prepare as upstream_prepare

from scripts.schemas.exceptions import SchemaError
from scripts.schemas.native import prepare as prepare_native
from scripts.schemas.records import Manifest, Snapshot

LOGGER = logging.getLogger(__name__)


def prepare(root: Path, manifest: Manifest, version: str) -> Snapshot:
    """
    Materialize exactly one selected schema version from the shared upstream commit.

    Args:
        root (Path): Existing checkout owning the ignored schema cache.
        manifest (Manifest): Frozen, freshly admitted compatibility manifest.
        version (str): Exact selected upstream Kubernetes patch version.

    Returns:
        Snapshot: Integrity-checked strict schemas and original license beneath .cache/.

    Raises:
        SchemaError: Selection, snapshot bytes or upstream file modes disagree with the source tree.
    """
    if version not in {target.kubernetes for target in manifest.targets}:
        raise SchemaError("Requested schema version is outside the frozen GKE matrix")
    cache = root / ".cache/schemas/upstream" / manifest.schema_revision
    # The installed library owns sparse checkout, locking and content-addressed snapshot creation.
    configuration = json.loads(upstream_prepare(cache, version, revision=manifest.schema_revision))
    path = Path(configuration["schemas"])
    repository = cache / "repository"
    folder = f"v{version}-standalone-strict"
    entries = git(repository, "ls-tree", "-r", "--format=%(objectmode) %(objectname) %(path)", f"{manifest.schema_revision}:{folder}")
    expected: dict[str, str] = {}
    for entry in entries.splitlines():
        mode, identity, name = entry.split(" ", 2)
        if mode != "100644" or "/" in name or not name.endswith(".json"):
            raise SchemaError("Upstream strict schema trees require ordinary JSON files")
        expected[name] = identity
    actual = {file.name for file in path.iterdir()}
    if not expected or actual != expected.keys():
        raise SchemaError("Cached schema inventory differs from the frozen upstream tree")
    for name, identity in expected.items():
        file = path / name
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 16 * 1024 * 1024:
            raise SchemaError("Cached schemas require bounded ordinary files")
        content = file.read_bytes()
        blob = b"blob " + str(len(content)).encode() + b"\0" + content
        if hashlib.sha1(blob, usedforsecurity=False).hexdigest() != identity:
            raise SchemaError("Cached schema bytes differ from their upstream Git object")
    # Preserve upstream licensing in the ignored source cache, alongside the pinned checkout.
    license_bytes = subprocess.check_output(["git", "-C", str(repository), "show", manifest.schema_revision + ":LICENSE"], timeout=60)
    license_path = cache / ("LICENSE-" + manifest.schema_revision)
    license_path.write_bytes(license_bytes)
    LOGGER.info("Sparse schema source verified: version=%s revision=%s files=%s", version, manifest.schema_revision, len(expected))
    source = next(source for source in manifest.native_sources if source.version == version)
    crd_schema = prepare_native(root, source)
    evidence = root / ".cache/validation/helm" / version
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "schema-source.json").write_text(
        json.dumps(
            {
                "version": version,
                "repository": manifest.schema_repository,
                "revision": manifest.schema_revision,
                "tree": configuration["identity"],
                "license_sha256": hashlib.sha256(license_bytes).hexdigest(),
                "kubernetes_revision": source.revision,
                "openapi_sha256": source.openapi_sha256,
            },
            sort_keys=True,
        )
        + "\n"
    )
    return Snapshot(version, manifest.schema_revision, configuration["identity"], path, license_path, cache, crd_schema)
