"""
Preserve declared dashboard fields while normalizing through Grafana's official models.
"""

from __future__ import annotations

import json

from grafana_foundation_sdk.cog.encoder import JSONEncoder
from grafana_foundation_sdk.models import barchart, nodegraph
from grafana_foundation_sdk.models.dashboard import Dashboard

from scripts.crds.compiler import mapping


def preserve(original: object, recovered: object, path: str = "dashboard") -> None:
    """
    Accept vendor-added defaults while diagnosing dropped or changed declared fields.

    Args:
        original (object): Explicit source-owned JSON value.
        recovered (object): Vendor-model round trip.
        path (str): Diagnostic path excluding private values.

    Returns:
        None: Every declared leaf retains its meaning.

    Raises:
        ValueError: A declared field or list coordinate changes during conversion.
    """
    if isinstance(original, dict):
        if not isinstance(recovered, dict):
            raise ValueError(f"Grafana model changed an object: {path}")
        for key, value in original.items():
            if key not in recovered:
                raise ValueError(f"Grafana model dropped a field: {path}.{key}")
            preserve(value, recovered[key], f"{path}.{key}")
    elif isinstance(original, list):
        if not isinstance(recovered, list) or len(original) != len(recovered):
            raise ValueError(f"Grafana model changed a list: {path}")
        for index, (a, b) in enumerate(zip(original, recovered, strict=True)):
            preserve(a, b, f"{path}[{index}]")
    elif original != recovered:
        raise ValueError(f"Grafana model changed a declared value: {path}")


def normalize(document: dict[str, object]) -> dict[str, object]:
    """
    Apply official dashboard and native plugin models with explicit preservation checks.

    Args:
        document (dict[str, object]): Source-owned dashboard before vendor defaults.

    Returns:
        dict[str, object]: Stable vendor-normalized Grafana JSON.
    """
    recovered = mapping(json.loads(json.dumps(Dashboard.from_json(document).to_json(), cls=JSONEncoder)))
    preserve(document, recovered)
    panels = recovered.get("panels", [])
    if isinstance(panels, list):
        for panel in panels:
            if isinstance(panel, dict) and isinstance(panel.get("options"), dict):
                if panel.get("type") == "nodeGraph":
                    preserve(
                        panel["options"], json.loads(json.dumps(nodegraph.Options.from_json(panel["options"]).to_json(), cls=JSONEncoder))
                    )
                elif panel.get("type") == "barchart":
                    preserve(
                        panel["options"], json.loads(json.dumps(barchart.Options.from_json(panel["options"]).to_json(), cls=JSONEncoder))
                    )
    return recovered
