"""
Project authoritative module variables into thin workload Terraform roots.
"""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def projection(content: str, omitted: frozenset[str]) -> str:
    """
    Preserve top-level variable declarations while excluding root-owned local paths.

    Args:
        content (str): Maintained variables-only module source in Terraform's formatted layout.
        omitted (frozenset[str]): Exact variable names supplied as root-local constants.

    Returns:
        str: Original variable blocks in their source order, with selected blocks excluded.

    Raises:
        ValueError: Declarations are empty, duplicated or omit an unknown input.
    """
    names = re.findall(r'^variable "([^"]+)"', content, re.MULTILINE)
    if len(names) != len(set(names)) or not names or omitted - set(names):
        raise ValueError("Module projections require unique known variable declarations")
    blocks = re.split(r'(?=^variable ")', content, flags=re.MULTILINE)
    return "".join(block for block in blocks if not any(block.startswith(f'variable "{name}"') for name in omitted))


def main() -> None:
    """
    Refresh or verify generated root inputs with explicit diagnostics.

    Returns:
        None: Every projection is current or argparse reports a stale source binding.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    root = Path(__file__).resolve().parents[1]
    for module, omitted in (
        ("lab-cluster", frozenset[str]()),
        ("lab-platform", frozenset({"chart_path", "controller_profile"})),
    ):
        source = Path("terraform/modules") / module / "variables.tf"
        target = root / "terraform/projects/lab" / module.removeprefix("lab-") / "variables.tf"
        LOGGER.info("Checking workload Terraform input projection: module=%s", module)
        prefix = f"# Generated from {source.as_posix()} by scripts/refresh-roots.py.\n"
        content = prefix + projection((root / source).read_text(), omitted)
        if target.read_text() != content:
            if args.check:
                parser.error("Terraform root inputs are stale; run python scripts/refresh-roots.py")
            target.write_text(content)
    # Tests use the deployed provider versions and signed hashes through a backend-free native root.
    versions_source = Path("terraform/projects/lab/platform/versions.tf")
    versions = (root / versions_source).read_text()
    if versions.count('  backend "gcs" {}\n') != 1:
        parser.error("The test-root projection requires the declared single GCS backend")
    projections = {
        "versions.tf": f"# Generated from {versions_source.as_posix()} by scripts/refresh-roots.py.\n"
        + versions.replace('  backend "gcs" {}\n', ""),
        ".terraform.lock.hcl": (root / "terraform/projects/lab/platform/.terraform.lock.hcl").read_text(),
    }
    for name, content in projections.items():
        target = root / "tests/terraform" / name
        if not target.exists() or target.read_text() != content:
            if args.check:
                parser.error("Terraform test-root inputs are stale; run python scripts/refresh-roots.py")
            target.write_text(content)
    LOGGER.info("Workload and test-root Terraform input projections are current")


if __name__ == "__main__":
    main()
