"""
Invoke the upstream sparse-schema API with the owning caller's isolated environment.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from hypothesis_helm.schemas.kubernetes.conformity import prepare


def main() -> None:
    """
    Preserve upstream locking and snapshot behavior while emitting a private result file.

    Returns:
        None: The bounded owner receives the original validator configuration.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    logging.info("Upstream schema preparation started: version=%s", args.version)
    configuration = prepare(args.cache, args.version, revision=args.revision)
    args.output.write_text(configuration)
    logging.info("Upstream schema preparation completed: version=%s", args.version)


if __name__ == "__main__":
    main()
