"""
Resolve owned inputs once and serialize deterministic observability outputs with provenance.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from scripts.crds.compiler import mapping
from scripts.observability.contracts import dashboard, variable
from scripts.observability.rules import build_rules
from scripts.observability.views import pool_view, scaling_view, traffic_view


def outputs(root: Path) -> dict[str, bytes]:
    """
    Generate presentation bytes entirely from explicit repository inputs.

    Args:
        root (Path): Existing project checkout with service, pool and profile declarations.

    Returns:
        dict[str, bytes]: Relative owned chart output paths and their complete bytes.
    """
    pools = mapping(json.loads((root / "terraform/modules/cluster/files/pools.json").read_text()))
    inventory = mapping(json.loads((root / ".config/observability.json").read_text()))
    palette = json.loads((root / ".config/observability-palette.json").read_text())["colors"]
    profiles = {p.stem: json.loads(p.read_text()) for p in sorted((root / "helm/outsystems/files/load").glob("*.json"))}
    rules = build_rules(pools, inventory)
    scaling_panels, selectors = scaling_view()
    pool_panels, nodes = pool_view()
    edge_panels = traffic_view()
    for item in [*scaling_panels, *pool_panels, *edge_panels]:
        item["fieldConfig"]["overrides"] = [
            {
                "matcher": {"id": "byRegexp", "options": ".*pid.*"},
                "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": palette["read"]}}],
            },
            {
                "matcher": {"id": "byRegexp", "options": ".*static.*"},
                "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": palette["control"]}}],
            },
        ]
    result = {
        "files/dashboards/scaling.json": dashboard("outsystems-scaling", "OutSystems - Strong and weak scaling", scaling_panels, selectors),
        "files/dashboards/node-groups.json": dashboard(
            "outsystems-node-groups", "OutSystems - Every node group and service", pool_panels, nodes
        ),
        "files/dashboards/traffic-map.json": dashboard(
            "outsystems-traffic",
            "OutSystems - Measured platform traffic and latency",
            edge_panels,
            [
                variable("cluster", "label_values(outsystems_edge_seconds_count,cluster)"),
                variable("stack", "label_values(outsystems_edge_seconds_count,stack)"),
            ],
        ),
        "files/service-inventory.json": {
            **inventory,
            "node_groups": pools,
            "profiles": {
                name: {"question": p["question"], "kind": p["kind"], "requirements": p["requirements"]} for name, p in profiles.items()
            },
        },
    }
    encoded = {name: (json.dumps(value, indent=2, sort_keys=True) + "\n").encode() for name, value in result.items()}
    encoded["files/recording-rules.yaml"] = yaml.safe_dump(rules, sort_keys=False, width=140).encode()
    sources = [
        root / ".config/observability.json",
        root / "terraform/modules/cluster/files/pools.json",
        *sorted((root / "scripts/observability").glob("*.py")),
        root / "scripts/observability/vendor.py",
        root / ".config/observability-palette.json",
        *sorted((root / "helm/outsystems/files/load").glob("*.json")),
    ]
    encoded["files/observability-provenance.json"] = (
        json.dumps(
            {
                "version": 1,
                "sources": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                "outputs": {name: hashlib.sha256(data).hexdigest() for name, data in encoded.items()},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode()
    return encoded
