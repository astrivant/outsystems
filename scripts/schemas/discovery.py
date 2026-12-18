"""
Compile published GKE changes into a fresh, replayable three-minor compatibility manifest.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING

from attrs import define, field
from cattrs import Converter
from cattrs.errors import ClassValidationError
from hypothesis_helm.schemas.kubernetes.conformity import REPOSITORY

from scripts.downloads import public_bytes
from scripts.schemas.exceptions import SchemaError
from scripts.schemas.git import git
from scripts.schemas.native import capture
from scripts.schemas.records import Manifest, Policy, Target, converter

if TYPE_CHECKING:
    from collections.abc import Callable

LOGGER = logging.getLogger(__name__)
ATOM = "{http://www.w3.org/2005/Atom}"
VERSION = re.compile(r"(?<![\w.])([1-9][0-9]*\.[0-9]+\.[0-9]+-gke\.[0-9]+)(?![\w.+-])")


@define
class Changes(HTMLParser):
    """
    Extract explicit availability lists while ignoring defaults and upgrade targets.

    Attributes:
        additions (set[str]): Versions expressly added by this release entry.
        removals (set[str]): Versions expressly removed by this release entry.
        stack (list[list[str]]): Text for currently open list items.
    """

    additions: set[str] = field(factory=set)
    removals: set[str] = field(factory=set)
    stack: list[list[str]] = field(factory=list)

    def __attrs_post_init__(self) -> None:
        """
        Initialize the parent HTML parser after creating isolated availability state.

        Returns:
            None: The parser is ready to consume decoded release-note HTML.
        """
        super().__init__(convert_charrefs=True)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """
        Begin one list-item text scope.

        Args:
            tag (str): HTML element name.
            attrs (list[tuple[str, str | None]]): Parser-provided attributes.

        Returns:
            None: List-item nesting is retained for parent labels.
        """
        if tag == "li":
            self.stack.append([])

    def handle_data(self, data: str) -> None:
        """
        Keep nested version text associated with its explicit availability label.

        Args:
            data (str): Decoded element text.

        Returns:
            None: Active list-item scopes receive the text fragment.
        """
        for text in self.stack:
            text.append(data)

    def handle_endtag(self, tag: str) -> None:
        """
        Admit versions from supported availability labels alone.

        Args:
            tag (str): Closing HTML element name.

        Returns:
            None: Matching parent lists update their corresponding sets.
        """
        if tag == "li" and self.stack:
            text = " ".join(" ".join(self.stack.pop()).split())
            if text.startswith("The following versions are now available"):
                self.additions.update(VERSION.findall(text))
            elif text.startswith("The following versions are no longer available"):
                self.removals.update(VERSION.findall(text))


def select(content: bytes, count: int) -> tuple[Target, ...]:
    """
    Apply dated feed deltas and select the numerically newest build per minor.

    Args:
        content (bytes): Bounded official Atom feed with HTML availability lists.
        count (int): Required number of distinct stable minor versions.

    Returns:
        tuple[Target, ...]: Exactly count targets, ordered by descending numeric version.

    Raises:
        SchemaError: Feed structure, dated identities or minor coverage is incomplete.
    """
    try:
        document = ET.fromstring(content)
    except ET.ParseError as error:
        raise SchemaError("GKE release feed must be valid Atom XML") from error
    entries = document.findall(ATOM + "entry")
    if document.tag != ATOM + "feed" or not entries or count < 1:
        raise SchemaError("GKE release feed requires dated entries and positive minor coverage")
    dated: list[tuple[datetime, Changes]] = []
    for entry in entries:
        updated = entry.findtext(ATOM + "updated", "")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]+(?:Z|[+-][0-9:]+)", updated):
            raise SchemaError("GKE release entry has an unsupported observation date")
        try:
            timestamp = datetime.fromisoformat(updated)
        except ValueError as error:
            raise SchemaError("GKE release entry has an invalid date") from error
        changes = Changes()
        changes.feed(entry.findtext(ATOM + "content", ""))
        changes.close()
        dated.append((timestamp, changes))
    available: set[str] = set()
    # Replay oldest to newest so withdrawn builds stay excluded from the final selection.
    for _, changes in sorted(dated, key=lambda item: item[0]):
        available.update(changes.additions)
        available.difference_update(changes.removals)
    ranked = sorted(available, key=lambda value: tuple(map(int, value.replace("-gke.", ".").split("."))), reverse=True)
    selected: dict[str, Target] = {}
    for version in ranked:
        upstream = version.split("-gke.")[0]
        minor = upstream.rsplit(".", 1)[0]
        selected.setdefault(minor, Target(upstream, version))
    if len(selected) < count:
        raise SchemaError("Published GKE feed lacks the required stable minor coverage")
    return tuple(selected.values())[:count]


def policy(root: Path) -> tuple[Policy, str]:
    """
    Read schema selection policy from its single project-owned configuration path.

    Args:
        root (Path): Existing project checkout.

    Returns:
        tuple[Policy, str]: Validated immutable settings and their exact byte digest.

    Raises:
        SchemaError: Policy types or bounds leave the supported configuration domain.
    """
    content = (root / ".config/schemas/policy.json").read_bytes()
    try:
        result = converter().structure(json.loads(content), Policy)
    except (ClassValidationError, ValueError) as error:
        raise SchemaError("Schema policy must match its typed configuration contract") from error
    if result.channel not in {"RAPID", "REGULAR", "STABLE"} or result.minor_count != 3 or not 60 <= result.refresh_seconds <= 604800:
        raise SchemaError("Schema policy requires three minors, a supported GKE channel and a bounded refresh interval")
    return result, hashlib.sha256(content).hexdigest()


def read(root: Path, now: int) -> Manifest:
    """
    Admit one frozen manifest with fresh observations and exact public source identities.

    Args:
        root (Path): Existing project checkout with an ignored resolved manifest.
        now (int): Current UTC Unix epoch resolved at the command boundary.

    Returns:
        Manifest: Fresh targets bound to the current policy and one upstream commit.

    Raises:
        SchemaError: Manifest metadata is stale, malformed or differs from its policy.
    """
    settings, identity = policy(root)
    try:
        result = converter().structure(json.loads((root / ".cache/schemas/matrix.json").read_bytes()), Manifest)
    except (OSError, ValueError, ClassValidationError) as error:
        raise SchemaError("Resolve the GKE schema matrix before validation") from error
    expected_url = f"https://docs.cloud.google.com/feeds/gke-{settings.channel.lower()}-channel-release-notes.xml"
    if (
        result.format != 2
        or result.policy_sha256 != identity
        or result.feed_url != expected_url
        or result.schema_repository != REPOSITORY
        or not re.fullmatch(r"[a-f0-9]{40}", result.schema_revision)
        or not re.fullmatch(r"[a-f0-9]{64}", result.feed_sha256)
        or not 0 <= now - result.observed_at_epoch < settings.refresh_seconds
        or len(result.native_sources) != settings.minor_count
        or {source.version for source in result.native_sources} != {target.kubernetes for target in result.targets}
        or any(
            not re.fullmatch(r"[a-f0-9]{40}", source.revision)
            or not re.fullmatch(r"[a-f0-9]{64}", source.openapi_sha256)
            or not re.fullmatch(r"[a-f0-9]{64}", source.license_sha256)
            for source in result.native_sources
        )
        or len(result.targets) != settings.minor_count
        or len({target.kubernetes.rsplit(".", 1)[0] for target in result.targets}) != settings.minor_count
        or any(not VERSION.fullmatch(target.gke) or target.gke.split("-gke.")[0] != target.kubernetes for target in result.targets)
    ):
        raise SchemaError("GKE schema matrix is stale or differs from its checked source contract")
    return result


def resolve(root: Path, now: int, force: bool = False, fetch: Callable[[str, int], bytes] = public_bytes) -> Manifest:
    """
    Reuse fresh metadata or atomically freeze authoritative discovery for every worker.

    Args:
        root (Path): Existing project checkout owning ignored cache directories.
        now (int): Current UTC Unix epoch resolved by the caller.
        force (bool): Explicitly refresh even when the existing manifest remains fresh.
        fetch (Callable[[str, int], bytes]): Bounded public HTTP adapter for offline regressions.

    Returns:
        Manifest: Three current targets and one immutable schema source revision.

    Raises:
        SchemaError: Available versions or the upstream Git identity are unsupported.
    """
    settings, identity = policy(root)
    if now < 0:
        raise SchemaError("Schema discovery requires a nonnegative Unix epoch")
    if not force:
        try:
            return read(root, now)
        except SchemaError:
            pass
    url = f"https://docs.cloud.google.com/feeds/gke-{settings.channel.lower()}-channel-release-notes.xml"
    LOGGER.info("Discovering published GKE versions: channel=%s minors=%s", settings.channel, settings.minor_count)
    content = fetch(url, 2 * 1024 * 1024)
    targets = select(content, settings.minor_count)
    reference = git(root, "ls-remote", REPOSITORY, "refs/heads/master").split()
    if len(reference) != 2 or reference[1] != "refs/heads/master":
        raise SchemaError("Schema upstream returned an unsupported branch identity")
    revision = reference[0]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise SchemaError("Schema upstream must resolve to an immutable Git commit")
    result = Manifest(2, now, identity, url, hashlib.sha256(content).hexdigest(), REPOSITORY, revision, targets, capture(root, targets))
    directory = root / ".cache/schemas"
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(Converter().unstructure(result), stream, sort_keys=True, indent=2)
        stream.write("\n")
    temporary.replace(directory / "matrix.json")
    LOGGER.info("GKE schema matrix frozen: versions=%s revision=%s", ",".join(target.kubernetes for target in targets), revision)
    return result
