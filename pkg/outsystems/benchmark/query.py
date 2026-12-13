"""
Read a single explicit capacity observation from Prometheus's public query API.
"""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from collections.abc import Mapping


class CapacityReader:
    """
    Own a bounded HTTP client; observations grant zero mutation capability.
    """

    def __init__(self, url: str, expression: str) -> None:
        """
        Resolve the external endpoint once without logging it.

        Args:
            url (str): Explicit Prometheus origin, including optional API prefix.
            expression (str): Query expected to return exactly one numeric sample.
        """
        from outsystems_client.configuration import endpoint

        self.url = endpoint(url)
        self.expression = expression
        self.client = httpx.Client(timeout=5, follow_redirects=False, trust_env=False)

    def close(self) -> None:
        """
        Close the owned query pool.

        Returns:
            None: All query connections are closed.
        """
        self.client.close()

    def read(self) -> float | None:
        """
        Read the selected capacity expression.

        Returns:
            float | None: One observed finite value or missing evidence.
        """
        return self.read_query(self.expression)

    def read_query(self, expression: str) -> float | None:
        """
        Treat failed, empty, multiple or nonfinite samples as missing capacity evidence.

        Args:
            expression (str): Explicit read-only Prometheus expression.

        Returns:
            float | None: One finite observed capacity value, otherwise explicit missing evidence.
        """
        try:
            with self.client.stream("GET", self.url + "api/v1/query", params={"query": expression}) as response:
                response.raise_for_status()
                body = bytearray()
                for block in response.iter_bytes():
                    if len(body) + len(block) > 65536:
                        return None
                    body.extend(block)
                value = json.loads(body)
            if not isinstance(value, dict) or value.get("status") != "success":
                return None
            data = value.get("data")
            if not isinstance(data, dict) or data.get("resultType") != "vector":
                return None
            rows = data.get("result")
            if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
                return None
            sample = rows[0].get("value")
            if not isinstance(sample, list) or len(sample) != 2 or not isinstance(sample[1], str):
                return None
            result = float(sample[1])
            return result if math.isfinite(result) and result > 0 else None
        except httpx.HTTPError, ValueError:
            return None


def capacity_reader(source: Mapping[str, str], required: bool) -> CapacityReader | None:
    """
    Resolve query configuration from the owning process snapshot.

    Args:
        source (Mapping[str, str]): Central application environment.
        required (bool): Strong/weak studies require a real capacity query.

    Returns:
        CapacityReader | None: Owned reader or an explicitly absent optional observation.

    Raises:
        ValueError: A scaling study lacks its endpoint or query.
    """
    url, query = source.get("OUTSYSTEMS_PROMETHEUS_URL", ""), source.get("OUTSYSTEMS_CAPACITY_QUERY", "")
    if required and (not url or not query):
        raise ValueError("Scaling studies require a Prometheus endpoint and an explicit capacity query")
    return CapacityReader(url, query) if url and query else None
