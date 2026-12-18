"""
Verify the application import belongs to the selected container delivery stage.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import outsystems

LOGGER = logging.getLogger(__name__)


def main() -> None:
    """
    Check an explicitly selected package root without opening network dependencies.

    Returns:
        None: The imported package belongs to the selected stage.

    Raises:
        SystemExit: The delivery stage imports a package from a different source root.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-root", required=True, type=Path)
    parser.add_argument("--debug", action="store_true")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if arguments.debug else logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("Container package origin check started")
    if not Path(outsystems.__file__).resolve().is_relative_to(arguments.expected_root.resolve()):
        LOGGER.error("The imported application belongs to a different delivery stage")
        raise SystemExit(1)
    LOGGER.info("Container package origin check passed")


if __name__ == "__main__":
    main()
