"""
Check source-bound measured coverage, empty scope and malformed report behavior.
"""

from __future__ import annotations

import json

import pytest

from scripts.coverage import render, summarize


def test_coverage_preserves_counts_source_and_measurement_digest() -> None:
    """
    Produce the same badge for the same immutable measurement.

    Returns:
        None: Scope, counts, percentage and digest are explicit and deterministic.
    """
    report = b'{"totals":{"num_statements":40,"covered_lines":30},"files":{"pkg/outsystems/cli.py":{}}}'
    result = summarize(report, "a" * 40)
    assert result.percent == 75
    assert result.source == "a" * 40
    assert len(result.report_sha256) == 64
    assert "Python lines: 75.0%" in render(result)
    assert result == summarize(report, "a" * 40)


@pytest.mark.parametrize("total,covered", [(3, 4), (-1, 0), (True, 1), (5, -1), (None, 0)])
def test_coverage_rejects_invalid_counts(total: object, covered: object) -> None:
    """
    Reject impossible or ambiguous counts instead of publishing fabricated percentages.

    Args:
        total (object): Generated invalid total count.
        covered (object): Generated invalid covered count.

    Returns:
        None: Malformed totals fail at the boundary.
    """
    with pytest.raises(ValueError):
        summarize(json.dumps({"totals": {"num_statements": total, "covered_lines": covered}}).encode(), "a" * 40)


def test_empty_scope_and_foreign_scope_are_explicit() -> None:
    """
    Represent an empty denominator and reject reports from unrelated source.

    Returns:
        None: Empty input stays unavailable and foreign files fail validation.
    """
    report: dict[str, object] = {"totals": {"num_statements": 0, "covered_lines": 0}, "files": {}}
    result = summarize(json.dumps(report).encode(), "b" * 40)
    assert result.percent is None and "unavailable" in render(result)
    report["files"] = {"tests/test_coverage.py": {}}
    with pytest.raises(ValueError):
        summarize(json.dumps(report).encode(), "b" * 40)
    with pytest.raises(ValueError):
        summarize(b"{}", "main")
