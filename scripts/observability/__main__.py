"""
Refresh or verify dashboard sources and validate every emitted Prometheus expression.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

import yaml

from scripts.observability.native import promtool
from scripts.observability.render import outputs
from scripts.observability.vendor import normalize
from scripts.processes import run_tool

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


def check(root: Path, write: bool, native: bool) -> None:
    """
    Keep generated JSON, vendor model round trips and query grammar bound to the same inputs.

    Args:
        root (Path): Existing project checkout.
        write (bool): True explicitly refreshes the owned generated files.
        native (bool): True validates all queries with the pinned official Prometheus tool.

    Returns:
        None: Every selected contract passes.

    Raises:
        ValueError: Generated artifacts or vendor model preservation checks fail.
    """
    from outsystems.benchmark.models import read_profile

    for path in sorted((root / "helm/outsystems/files/load").glob("*.json")):
        read_profile(path)
    generated = outputs(root)
    dashboard_rules: list[dict[str, str]] = []
    for name, content in generated.items():
        path = root / "helm/outsystems" / name
        if "/dashboards/" in name:
            value = json.loads(content)
            # Vendor parsing checks model preservation; semantic query checks remain independent.
            recovered = normalize(value)
            for key in ("uid", "title", "panels", "templating"):
                if recovered.get(key) != value[key]:
                    raise ValueError(f"Grafana SDK round trip changed a dashboard contract: {name}:{key}")
            for panel in value["panels"]:
                for target in panel.get("targets", []):
                    expr = target["expr"].replace("$__rate_interval", "1m").replace("$__range", "1h")
                    expr = re.sub(r"\$\{[a-z_]+:regex\}", ".*", expr)
                    dashboard_rules.append({"record": f"dashboard_check_{len(dashboard_rules)}", "expr": expr})
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        elif not path.is_file() or path.read_bytes() != content:
            raise ValueError(f"Generated observability output is stale: {name}")
    if native:
        validator = promtool(root)
        cache = root / ".cache/observability"
        cache.mkdir(parents=True, exist_ok=True)
        queries = cache / "dashboard-rules.yaml"
        queries.write_text(yaml.safe_dump({"groups": [{"name": "dashboard-query-contracts", "rules": dashboard_rules}]}))
        run_tool([str(validator), "check", "rules", str(root / "helm/outsystems/files/recording-rules.yaml"), str(queries)], 60)
    LOGGER.info("Observability contracts passed: outputs=%s queries=%s", len(generated), len(dashboard_rules))


def main() -> None:
    """
    Expose deterministic refresh/check actions with INFO diagnostics on stderr.

    Returns:
        None: The selected source and optional native checks pass.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    check(ROOT, args.write, args.native)


if __name__ == "__main__":
    main()
