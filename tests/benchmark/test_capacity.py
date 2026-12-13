"""
Keep failed or ambiguous Prometheus evidence distinct from observed capacity.
"""

from __future__ import annotations

from http import HTTPStatus

import httpx
import pytest
from outsystems.benchmark.query import CapacityReader


@pytest.mark.parametrize(
    "samples,expected",
    [([], None), ([{"value": [1, "2"]}], 2.0), ([{"value": [1, "NaN"]}], None), ([{"value": [1, "2"]}, {"value": [1, "3"]}], None)],
)
def test_capacity_requires_one_finite_observed_value(samples: list[dict[str, object]], expected: float | None) -> None:
    """
    Reject missing, multiple and nonfinite samples without inventing zero capacity.

    Args:
        samples (list[dict[str, object]]): Explicit synthetic Prometheus result vector.
        expected (float | None): Supported finite observation or missing evidence.

    Returns:
        None: Only a single positive observation is accepted.
    """
    reader = CapacityReader("https://example.invalid", "fixture_capacity")
    reader.close()
    reader.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(HTTPStatus.OK, json={"status": "success", "data": {"resultType": "vector", "result": samples}})
        )
    )
    try:
        assert reader.read() == expected
    finally:
        reader.close()
