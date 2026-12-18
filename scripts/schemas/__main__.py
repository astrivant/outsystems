"""
Expose explicit schema discovery and sparse-cache preparation for local runs and CI.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import time
from pathlib import Path
from urllib.error import URLError

from cattrs import Converter

from scripts import env
from scripts.schemas.discovery import read, resolve
from scripts.schemas.exceptions import SchemaError
from scripts.schemas.runtime import prepare

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """
    Parse one operation and emit metadata separately from bounded stderr audit logs.

    Returns:
        None: The operation succeeds or exits with an actionable schema diagnostic.

    Raises:
        SchemaError: A GitHub output request lacks the provider command file; handled locally.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    discovery = commands.add_parser("resolve", help="Freeze fresh GKE targets and one upstream schema revision")
    discovery.add_argument("--force", action="store_true")
    discovery.add_argument("--github-output", action="store_true")
    cache = commands.add_parser("prepare", help="Prepare one selected strict schema tree in the ignored cache")
    cache.add_argument("--kubernetes-version", required=True)
    commands.add_parser("show", help="Read the fresh frozen matrix without network or cache mutation")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("Schema operation started: command=%s", args.command)
    try:
        now = int(time.time())
        manifest = resolve(ROOT, now, args.force) if args.command == "resolve" else read(ROOT, now)
        result = Converter().unstructure(manifest)
        if args.command == "prepare":
            snapshot = prepare(ROOT, manifest, args.kubernetes_version)
            result = {"version": snapshot.version, "revision": snapshot.revision, "tree": snapshot.tree}
        elif args.command == "resolve" and args.github_output:
            output = env.get("GITHUB_OUTPUT")
            if not output:
                raise SchemaError("--github-output requires the provider-supplied GITHUB_OUTPUT file")
            matrix = {"include": [Converter().unstructure(target) for target in manifest.targets]}
            with Path(output).open("a") as stream:
                stream.write("matrix=" + json.dumps(matrix, separators=(",", ":")) + "\n")
                stream.write(f"cache-key={manifest.observed_at_epoch}-{manifest.feed_sha256}\n")
                stream.write(f"schema-revision={manifest.schema_revision}\n")
        print(json.dumps(result, sort_keys=True))
    except (SchemaError, OSError, URLError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        LOGGER.error("Schema operation failed: %s", error)
        parser.exit(2)
    LOGGER.info("Schema operation passed: command=%s", args.command)


if __name__ == "__main__":
    main()
