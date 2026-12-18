"""
Name schema policy, frozen compatibility targets and prepared upstream snapshots.
"""

from __future__ import annotations

from pathlib import Path

from attrs import frozen
from cattrs import Converter

from scripts.schemas.exceptions import SchemaError


@frozen
class Policy:
    """
    Select a public GKE channel and the metadata refresh cadence.

    Attributes:
        channel (str): RAPID, REGULAR or STABLE published release channel.
        minor_count (int): Number of newest distinct stable minor versions.
        refresh_seconds (int): Maximum reusable observation age in seconds.
    """

    channel: str
    minor_count: int
    refresh_seconds: int


@frozen
class Target:
    """
    Bind the GKE build to its corresponding upstream Kubernetes patch.

    Attributes:
        kubernetes (str): Exact upstream major.minor.patch schema version.
        gke (str): Exact published GKE build, excluding alpha and preview releases.
    """

    kubernetes: str
    gke: str


@frozen
class NativeSource:
    """
    Bind official apiextensions validation to an exact upstream Kubernetes commit.

    Attributes:
        version (str): Exact upstream Kubernetes patch.
        revision (str): Immutable Kubernetes source commit resolved from its release tag.
        openapi_sha256 (str): Digest of the original apiextensions OpenAPI document.
        license_sha256 (str): Digest of the original upstream license.
    """

    version: str
    revision: str
    openapi_sha256: str
    license_sha256: str


@frozen
class Manifest:
    """
    Freeze source identities before compatibility workers begin.

    Attributes:
        format (int): Supported metadata representation version.
        observed_at_epoch (int): Successful source discovery time in UTC Unix seconds.
        policy_sha256 (str): Exact project policy byte digest.
        feed_url (str): Official public Google release-feed URL.
        feed_sha256 (str): Exact observed feed byte digest.
        schema_repository (str): Upstream schema repository consumed by Hypothesis Helm.
        schema_revision (str): Immutable upstream Git commit shared by every worker.
        targets (tuple[Target, ...]): Newest patch/build from each selected minor, newest first.
        native_sources (tuple[NativeSource, ...]): Official CRD root contracts for every selected patch.
    """

    format: int
    observed_at_epoch: int
    policy_sha256: str
    feed_url: str
    feed_sha256: str
    schema_repository: str
    schema_revision: str
    targets: tuple[Target, ...]
    native_sources: tuple[NativeSource, ...]


@frozen
class Snapshot:
    """
    Carry an integrity-checked sparse schema checkout into validators.

    Attributes:
        version (str): Selected upstream Kubernetes patch version.
        revision (str): Immutable upstream source commit.
        tree (str): Git tree identity of the selected strict schema directory.
        path (Path): Ignored local directory containing that complete schema tree.
        license (Path): Ignored original upstream license file.
        cache (Path): Revision-isolated upstream cache passed to property workers.
        crd_schema (Path): Official apiextensions root schema for the same Kubernetes patch.
    """

    version: str
    revision: str
    tree: str
    path: Path
    license: Path
    cache: Path
    crd_schema: Path


def exact_string(value: object, target: type[str]) -> str:
    """
    Preserve external string types instead of coercing other JSON scalars.

    Args:
        value (object): Decoded external value.
        target (type[str]): Requested cattrs string target.

    Returns:
        str: Original string value.

    Raises:
        SchemaError: The external value has another scalar type.
    """
    if type(value) is not str:
        raise SchemaError("Schema metadata requires an exact string type")
    return value


def exact_integer(value: object, target: type[int]) -> int:
    """
    Preserve integer inputs while rejecting booleans and numeric strings.

    Args:
        value (object): Decoded external value.
        target (type[int]): Requested cattrs integer target.

    Returns:
        int: Original integer value.

    Raises:
        SchemaError: The external value has another scalar type.
    """
    if type(value) is not int:
        raise SchemaError("Schema metadata requires an exact integer type")
    return value


def converter() -> Converter:
    """
    Compose strict scalar and field admission for the named external contracts.

    Returns:
        Converter: Isolated converter preserving declared JSON types.
    """
    result = Converter(forbid_extra_keys=True)
    result.register_structure_hook(str, exact_string)
    result.register_structure_hook(int, exact_integer)
    return result
