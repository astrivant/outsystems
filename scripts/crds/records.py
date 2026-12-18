"""
Define the source lock, rendered input and compiled artifact receipt.
"""

from __future__ import annotations

from attrs import frozen


@frozen
class Source:
    """
    Pin one public chart archive and its redistributable license.

    Attributes:
        name (str): Chart dependency identity.
        version (str): Locked chart version.
        repository (str): Source-declared public Helm repository.
        archive_sha256 (str): Reviewed compressed archive digest.
        license_url (str): Version-bound public license URL.
        license_sha256 (str): Reviewed license digest.
        overrides (dict[str, bool]): CRD installer flags used only during local rendering.
        archive_name (str): Original archive filename when upstream differs from name-version.tgz.
    """

    name: str
    version: str
    repository: str
    archive_sha256: str
    license_url: str
    license_sha256: str
    overrides: dict[str, bool]
    archive_name: str = ""


@frozen
class SourceLock:
    """
    Bind compilation to the committed dependency lock and exact public sources.

    Attributes:
        version (int): Receipt format version.
        chart_lock_sha256 (str): Parent Chart.lock digest.
        sources (tuple[Source, ...]): Complete locked dependency inventory.
    """

    version: int
    chart_lock_sha256: str
    sources: tuple[Source, ...]


@frozen
class RenderedSource:
    """
    Carry one verified chart's decoded documents and checked license bytes.

    Attributes:
        source (Source): Source provenance.
        documents (tuple[object, ...]): Complete public rendering, filtered by the compiler.
        license (bytes): Original license bytes retained in every derived chart.
    """

    source: Source
    documents: tuple[object, ...]
    license: bytes


@frozen
class Part:
    """
    Describe one independently owned, bounded CRD chart.

    Attributes:
        name (str): Canonical CRD name.
        directory (str): Bundle-relative chart directory.
        suffix (str): Collision-checked stable Helm release suffix.
        manifest_sha256 (str): Retained manifest content digest.
        source (str): Owning public chart identity.
        original_sha256 (str): Original document's canonical JSON digest.
        payload_proxy_bytes (int): Encoded minimal Helm release sizing proxy.
    """

    name: str
    directory: str
    suffix: str
    manifest_sha256: str
    source: str
    original_sha256: str
    payload_proxy_bytes: int


@frozen
class Receipt:
    """
    Bind generated artifacts, conversion identities and every served GVK.

    Attributes:
        version (int): Bundle format version.
        namespace (str): Conversion webhook namespace.
        controller_release (str): Source-rendering controller release identity.
        manifest_sha256 (str): Aggregate retained definition digest.
        sources_sha256 (str): Exact source lock digest.
        charts (tuple[Part, ...]): Unique definition owners in canonical order.
        resource_schemas (dict[str, str]): Served API version/kind to bundle-relative JSON Schema.
        artifacts (dict[str, str]): Digests of every output except this self-describing receipt.
    """

    version: int
    namespace: str
    controller_release: str
    manifest_sha256: str
    sources_sha256: str
    charts: tuple[Part, ...]
    resource_schemas: dict[str, str]
    artifacts: dict[str, str]


@frozen
class Artifacts:
    """
    Return compiler-owned files without mutating caller-owned inputs.

    Attributes:
        receipt (Receipt): Complete provenance and output inventory.
        files (dict[str, bytes]): New bundle-relative output bytes owned by the caller.
    """

    receipt: Receipt
    files: dict[str, bytes]
