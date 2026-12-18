"""Build an approved O11 container bundle offline on a Windows Docker builder."""

import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
from zipfile import ZipFile

MAX_EXPANDED_BYTES = 2 * 1024**3
MAX_MEMBERS = 20_000


def extract_bundle(archive, directory):
    """Extract a bounded ZIP without aliases, links, or writes outside the build context."""
    with ZipFile(archive) as bundle:
        members = bundle.infolist()
        if len(members) > MAX_MEMBERS or sum(info.file_size for info in members) > MAX_EXPANDED_BYTES:
            raise ValueError("Bundle exceeds extraction limits")
        names = set()
        for info in members:
            name = info.filename.rstrip("/")
            parts = name.split("/")
            if (
                any(
                    not part or part in (".", "..") or part.endswith((" ", "."))
                    or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
                    or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", part.split(".")[0])
                    for part in parts
                )
                or name.casefold() in names
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise ValueError("Unsafe or duplicate bundle entry")
            names.add(name.casefold())
            target = directory.joinpath(*parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(info) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)


def build(bundle, expected, image):
    """Verify the delivered bytes before using the vendor Dockerfile."""
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("Expected a lowercase SHA-256 from the approved release record")
    if not re.fullmatch(r"o11-[a-z0-9][a-z0-9-]*:[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", image):
        raise ValueError("Use a local o11-<app>:<version> tag")
    with bundle.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("Bundle SHA-256 mismatch")
        source.seek(0)
        with tempfile.TemporaryDirectory(prefix="o11-bundle-") as scratch:
            directory = Path(scratch)
            extract_bundle(source, directory)
            if not (directory / PurePosixPath("Dockerfile")).is_file():
                raise ValueError("Expected a vendor-generated Dockerfile at the bundle root")
            os_platform = subprocess.check_output(["docker", "info", "--format", "{{.OSType}}"], text=True).strip()
            if os_platform != "windows":
                raise ValueError("Use a native Windows Docker engine")
            subprocess.run(
                ["docker", "build", "--platform", "windows/amd64",
                 "--label", f"org.astrivant.o11.bundle.sha256={expected}", "--tag", image, "."],
                cwd=directory, check=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="SHA-256 from the approved release record")
    parser.add_argument("--image", required=True, help="Local o11-<app>:<version> tag")
    args = parser.parse_args()
    build(args.bundle, args.sha256, args.image)
