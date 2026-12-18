"""
Install the exact official Prometheus query/rule validator from digest-pinned archives.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import platform
import re
import tarfile
from pathlib import Path

from attrs import frozen
from cattrs import Converter

from scripts.downloads import pinned_bytes

LOGGER = logging.getLogger(__name__)


@frozen
class Validator:
    """
    Bind the official version and platform archives to reviewed checksums.

    Attributes:
        version (str): Explicit stable upstream release.
        upstream (str): Public provenance URL.
        archive_sha256 (dict[str, str]): Platform-specific source archive hashes.
    """

    version: str
    upstream: str
    archive_sha256: dict[str, str]


def promtool(root: Path) -> Path:
    """
    Verify cached source bytes before deriving or accepting an executable.

    Args:
        root (Path): Existing project with the reviewed platform/checksum manifest.

    Returns:
        Path: Executable matching the exact member of its pinned upstream archive.

    Raises:
        ValueError: The platform, archive, member type or cached binary differs from the contract.
    """
    config = Converter(forbid_extra_keys=True).structure(json.loads((root / ".config/observability-tools.json").read_text()), Validator)
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", config.version):
        raise ValueError("Prometheus validation requires an explicit stable version")
    machine = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64", "AMD64": "amd64"}.get(platform.machine())
    coordinate = f"{platform.system().lower()}-{machine}"
    if coordinate not in config.archive_sha256:
        raise ValueError("Prometheus validation supports the declared Linux and macOS architectures")
    version = config.version
    expected = config.archive_sha256[coordinate]
    name = f"prometheus-{version}.{coordinate}"
    directory = root / ".cache/tools/prometheus" / version / coordinate
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "source.tar.gz"
    if not archive.exists():
        LOGGER.info("Downloading pinned Prometheus validator: version=%s platform=%s", version, coordinate)
        content = pinned_bytes(f"https://github.com/prometheus/prometheus/releases/download/v{version}/{name}.tar.gz", expected, 268435456)
        temporary = archive.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.replace(archive)
    if archive.stat().st_size > 268435456:
        raise ValueError("Cached Prometheus archive exceeds its source bound")
    content = archive.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("Cached Prometheus archive differs from its reviewed checksum")
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as source:
        member = source.getmember(name + "/promtool")
        if not member.isfile() or member.size > 419430400:
            raise ValueError("The pinned validator requires a bounded regular executable")
        stream = source.extractfile(member)
        if stream is None:
            raise ValueError("The pinned validator member is unavailable")
        binary = stream.read(member.size + 1)
    target = directory / "promtool"
    if target.exists() and (target.stat().st_size != len(binary) or target.read_bytes() != binary):
        raise ValueError("Cached Prometheus executable differs from its pinned source member")
    if not target.exists():
        target.write_bytes(binary)
        target.chmod(0o755)
    LOGGER.info("Pinned Prometheus validator accepted: version=%s platform=%s", version, coordinate)
    return target
