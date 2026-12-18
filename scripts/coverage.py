"""
Build a source-bound runtime line-coverage badge from the pytest-cov report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from pathlib import Path
from xml.sax.saxutils import escape

from attrs import frozen
from cattrs import Converter

LOGGER = logging.getLogger(__name__)
SCOPE = "Python runtime and standalone client; source contract suite; line coverage"


@frozen
class Totals:
    """
    Retain the authoritative measured line counts.

    Attributes:
        num_statements (int): Executable lines across both runtime packages.
        covered_lines (int): Lines exercised by the selected suite.
    """

    num_statements: int
    covered_lines: int


@frozen
class Receipt:
    """
    Bind the displayed counts to immutable source and exact measurement bytes.

    Attributes:
        source (str): Full Git commit of the tested source.
        report_sha256 (str): SHA-256 of the original coverage JSON.
        scope (str): Explicit measurement boundary.
        totals (Totals): Measured executable and covered lines.
        percent (float | None): Percentage, or unavailable for an empty scope.
    """

    source: str
    report_sha256: str
    scope: str
    totals: Totals
    percent: float | None


def summarize(report: bytes, source: str) -> Receipt:
    """
    Validate measured counts and preserve their source and report identity.

    Args:
        report (bytes): Unmodified coverage.py JSON produced by the selected tests.
        source (str): Full immutable tested Git commit.

    Returns:
        Receipt: Validated scope and counts without modifying the report.

    Raises:
        ValueError: Source, measured scope or integer counts are invalid.
    """
    if re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", source) is None:
        raise ValueError("Coverage requires a full tested source commit")
    data = json.loads(report)
    if not isinstance(data, dict):
        raise ValueError("Coverage report requires a JSON object")
    values = data.get("totals", {})
    if not isinstance(values, dict):
        raise ValueError("Coverage totals require a JSON object")
    total, covered = values.get("num_statements"), values.get("covered_lines")
    if type(total) is not int or type(covered) is not int or not 0 <= covered <= total:
        raise ValueError("Coverage requires valid nonnegative measured integer counts")
    files = data.get("files", {})
    if not isinstance(files, dict) or any(
        not isinstance(name, str)
        or not name.startswith(("pkg/outsystems/", "pkg/outsystems-client/outsystems_client/"))
        or ".." in Path(name).parts
        for name in files
    ):
        raise ValueError("Coverage files must belong to the declared runtime packages")
    return Receipt(source, hashlib.sha256(report).hexdigest(), SCOPE, Totals(total, covered), 100 * covered / total if total else None)


def render(receipt: Receipt) -> str:
    """
    Render a compact badge using only derived numbers and the fixed scope label.

    Args:
        receipt (Receipt): Validated source-bound measurement.

    Returns:
        str: Standalone accessible SVG with an explicit Python measurement label.
    """
    value = "unavailable" if receipt.percent is None else f"{receipt.percent:.1f}%"
    label = escape("Python lines: " + value)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="20" role="img" aria-label="' + label + '">'
        "<title>" + label + '</title><rect width="180" height="20" rx="3" fill="#285c4c"/>'
        '<text x="90" y="14" fill="white" text-anchor="middle" font-family="Verdana,sans-serif" font-size="11">' + label + "</text></svg>\n"
    )


def main() -> None:
    """
    Write the two bounded badge assets alongside the raw machine-readable reports.

    Returns:
        None: Badge and receipt were generated; invalid input preserves a nonzero exit.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=Path(".cache/coverage/coverage.json"))
    parser.add_argument("--output", type=Path, default=Path(".cache/coverage/badges"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.info("Coverage badge generation started")
    receipt = summarize(args.report.read_bytes(), args.source)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "coverage.svg").write_text(render(receipt))
    (args.output / "coverage.json").write_text(json.dumps(Converter().unstructure(receipt), indent=2) + "\n")
    LOGGER.info("Coverage badge generated: covered=%s total=%s", receipt.totals.covered_lines, receipt.totals.num_statements)


if __name__ == "__main__":
    main()
