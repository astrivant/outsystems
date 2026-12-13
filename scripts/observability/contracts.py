"""
Define typed Grafana presentation contracts and stable experiment-query helpers.
"""

from __future__ import annotations

from copy import deepcopy
from typing import NotRequired, TypedDict

from scripts.observability.vendor import normalize


class Grid(TypedDict):
    """
    Describe one dashboard panel's explicit grid bounds.

    Attributes:
        x (int): Left grid coordinate.
        y (int): Top grid coordinate.
        w (int): Width within Grafana's 24-column grid.
        h (int): Reserved row height.
    """

    x: int
    y: int
    w: int
    h: int


class Target(TypedDict):
    """
    Describe one native Prometheus query and its presentation shape.

    Attributes:
        refId (str): Stable frame identity, including nodes and edges.
        expr (str): Validated Prometheus expression.
        instant (NotRequired[bool]): Select one evaluation instant.
        format (NotRequired[str]): Table or time-series presentation.
        legendFormat (NotRequired[str]): Bounded source-derived legend fields.
    """

    refId: str
    expr: str
    instant: NotRequired[bool]
    format: NotRequired[str]
    legendFormat: NotRequired[str]


class Panel(TypedDict):
    """
    Keep mutable presentation assembly within a named Grafana panel contract.

    Attributes:
        id (int): Dashboard-local identity.
        title (str): Question answered by the panel.
        description (str): Measurement scope and interpretation.
        type (str): Native visualization kind.
        datasource (dict[str, str]): Provisioned Prometheus reference.
        gridPos (Grid): Explicit layout bounds.
        fieldConfig (dict[str, object]): Units and visual field settings.
        options (dict[str, object]): Native plugin configuration.
        targets (list[Target]): Source-bound query frames.
        transformations (NotRequired[list[dict[str, object]]]): Declared frame-shape conversions.
    """

    id: int
    title: str
    description: str
    type: str
    datasource: dict[str, str]
    gridPos: Grid
    fieldConfig: dict[str, object]
    options: dict[str, object]
    targets: list[Target]
    transformations: NotRequired[list[dict[str, object]]]


GROUP = "cluster,stack,study_id,profile,profile_sha,capacity_unit,controller,client,target_service,seed,trial,stage"
POINT = GROUP + ",capacity"
SELECT = (
    'cluster=~"${cluster:regex}",stack=~"${stack:regex}",study_id=~"${study_id:regex}",'
    'profile=~"${profile:regex}",controller=~"${controller:regex}",client=~"${client:regex}"'
)
NODE = 'cluster=~"${cluster:regex}",node_group=~"${node_group:regex}",workload_class=~"${workload_class:regex}"'
DS = {"type": "prometheus", "uid": "${datasource}"}


def edge_rates(metric: str, dimensions: str) -> str:
    """
    Prefer owned server evidence over forwarded copies of the same boundary.

    Args:
        metric (str): Counter or histogram-bucket family.
        dimensions (str): Explicit retained edge labels.

    Returns:
        str: Ordered PromQL fallback preserving missing boundaries.
    """
    expressions = [
        (
            "sum by("
            f"{dimensions}"
            ")(rate("
            f"{metric}"
            '{observer="'
            f"{observer}"
            '",cluster=~"${cluster:regex}",stack=~"${stack:regex}"}[$__rate_interval]))'
        )
        for observer in ("server", "server-header", "client-http")
    ]
    return f" or on({dimensions}) ".join(expressions)


def panel(number: int, title: str, expression: str, unit: str, description: str, *, kind: str = "timeseries") -> Panel:
    """
    Create one readable measured panel with explicit units and interpretation.

    Args:
        number (int): Stable dashboard-local identity and grid coordinate.
        title (str): Concise comparison question.
        expression (str): Prometheus expression retaining missing observations.
        unit (str): Grafana measurement unit.
        description (str): Source, aggregation and interpretation.
        kind (str): Native Grafana panel type.

    Returns:
        Panel: Complete panel using the selected Prometheus datasource.
    """
    return {
        "id": number,
        "title": title,
        "description": description,
        "type": kind,
        "datasource": DS,
        "gridPos": {"x": ((number - 1) % 2) * 12, "y": ((number - 1) // 2) * 9, "w": 12, "h": 9},
        "fieldConfig": {"defaults": {"unit": unit, "custom": {"spanNulls": False}}, "overrides": []},
        "options": {"legend": {"displayMode": "table", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
        "targets": [
            {
                "refId": "A",
                "expr": expression,
                "legendFormat": (
                    "{{node_group}} {{service}} {{source}} {{target}} {{capacity}} {{controller}} {{client}} "
                    "{{outcome}} {{status}} {{coverage}}"
                ),
            }
        ],
    }


def variable(name: str, query: str) -> dict[str, object]:
    """
    Expose wildcard-capable variables without embedding a real cluster identity.

    Args:
        name (str): Dashboard-owned variable name.
        query (str): Grafana Prometheus label-values query.

    Returns:
        dict[str, object]: A multiselect variable including an explicit all-value regex.
    """
    return {
        "name": name,
        "label": name.replace("_", " "),
        "type": "query",
        "datasource": DS,
        "query": query,
        "includeAll": True,
        "allValue": ".*",
        "multi": True,
        "refresh": 2,
        "current": {"text": "All", "value": "$__all"},
    }


def dashboard(uid: str, title: str, panels: list[Panel], variables: list[dict[str, object]]) -> dict[str, object]:
    """
    Compose a source-owned dashboard with finite queries and honest empty states.

    Args:
        uid (str): Stable project-scoped dashboard identity.
        title (str): Dashboard purpose.
        panels (list[Panel]): Ordered source-bound panel definitions.
        variables (list[dict[str, object]]): Additional query selectors.

    Returns:
        dict[str, object]: Provisionable Grafana classic dashboard JSON.
    """
    variables = deepcopy(variables)
    panels = deepcopy(panels)
    document: dict[str, object] = {
        "uid": uid,
        "title": title,
        "schemaVersion": 41,
        "version": 1,
        "editable": False,
        "tags": ["outsystems", "scaling"],
        "timezone": "browser",
        "time": {"from": "now-6h", "to": "now"},
        "refresh": "15s",
        "panels": panels,
        "templating": {"list": [{"name": "datasource", "type": "datasource", "query": "prometheus"}, *variables]},
    }
    for variable in variables:
        if variable["name"] in {"controller", "client", "profile"}:
            selected = {"controller": "pid", "client": "async", "profile": "strong-read"}[str(variable["name"])]
            variable["current"] = {"text": selected, "value": selected}
    return normalize(document)


def point(metric: str, selector: str = "") -> str:
    """
    Select complete accepted points without turning invalid or missing evidence into zero.

    Args:
        metric (str): Source summary gauge.
        selector (str): Extra experiment selector.

    Returns:
        str: Deduplicated historical trial point retaining all comparison identities.
    """
    match = SELECT + ("," + selector if selector else "")
    return (
        f"max by({POINT})(max_over_time({metric}{{{match}}}[$__range]) "
        f"and (max_over_time(outsystems_benchmark_valid{{{match}}}[$__range]) == 1) "
        f"and (max_over_time(outsystems_benchmark_slo_pass{{{match}}}[$__range]) == 1))"
    )
