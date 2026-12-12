"""
Project authoritative module variables into the thin workload Terraform root.
"""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def main() -> None:
    """
    Refresh or verify generated root inputs with explicit diagnostics.

    Returns:
        None: The projection is current or argparse reports a stale source binding.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    root = Path(__file__).resolve().parents[1]
    LOGGER.info("Checking workload Terraform input projection")
    content = (root / "terraform/modules/lab-cluster/variables.tf").read_text()
    prefix = "# Generated from terraform/modules/lab-cluster/variables.tf by scripts/refresh-roots.py.\n"
    target = root / "terraform/projects/lab/cluster/variables.tf"
    # Module variable blocks are the source; a root projection introduces no alternate types.
    names = re.findall(r'^variable "([^"]+)"', content, re.MULTILINE)
    if len(names) != len(set(names)) or not names:
        parser.error("The module must declare unique named inputs")
    if target.read_text() != prefix + content:
        if args.check:
            parser.error("Terraform root inputs are stale; run python scripts/refresh-roots.py")
        target.write_text(prefix + content)
    LOGGER.info("Workload Terraform input projection is current")


if __name__ == "__main__":
    main()
