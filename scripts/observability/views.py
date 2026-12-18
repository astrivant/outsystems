"""
Compose scaling, per-service resource and measured traffic-map dashboard views.
"""

from __future__ import annotations

from scripts.observability.contracts import GROUP, NODE, SELECT, Panel, edge_rates, panel, point, variable


def scaling_view() -> tuple[list[Panel], list[dict[str, object]]]:
    """
    Compare matched strong and weak trial points with raw failure evidence.

    Returns:
        tuple[list[Panel], list[dict[str, object]]]: Source-owned panel and selector definitions.
    """
    selectors = [
        variable("cluster", "label_values(outsystems_benchmark_seconds,cluster)"),
        variable("stack", "label_values(outsystems_benchmark_seconds,stack)"),
        variable("study_id", "label_values(outsystems_benchmark_seconds,study_id)"),
        variable("profile", "label_values(outsystems_benchmark_seconds,profile)"),
        variable("controller", "label_values(outsystems_benchmark_seconds,controller)"),
        variable("client", "label_values(outsystems_benchmark_seconds,client)"),
    ]
    scaling_panels: list[Panel] = []
    for kind in ("strong", "weak"):
        elapsed = point("outsystems_benchmark_seconds", f'kind="{kind}"')
        baseline = point("outsystems_benchmark_seconds", f'kind="{kind}",capacity="1"')
        ratio = f"({baseline}) / on({GROUP}) group_right() ({elapsed})"
        capacities = point("outsystems_benchmark_capacity", 'kind="strong"')
        efficiency = f"({ratio}) / ({capacities})" if kind == "strong" else ratio
        for title, expr, unit in [
            (f"{kind.title()} scaling: how does wall time change?", elapsed, "s"),
            (f"{kind.title()} scaling: what fraction of ideal scaling remains?", efficiency, "percentunit"),
        ]:
            n = len(scaling_panels) + 1
            p = panel(
                n,
                title,
                expr,
                unit,
                (
                    "Accepted complete points only. Strong: fixed total work, efficiency T1/(p*Tp). Weak: fixed"
                    " work per capacity unit, efficiency T1/Tp. Paired trial/profile/controller/client/unit "
                    "identities remain separate."
                ),
                kind="barchart",
            )
            p["targets"][0]["expr"] = f'label_join(({expr}),"comparison"," / ","capacity","controller","client","trial")'
            p["targets"][0]["instant"] = True
            p["targets"][0]["format"] = "table"
            p["options"] = {
                "xField": "comparison",
                "orientation": "vertical",
                "showValue": "always",
                "stacking": "none",
                "xTickLabelRotation": 30,
                "xTickLabelMaxLength": 36,
            }
            p["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Time": True}}}]
            scaling_panels.append(p)
    scaling_panels.extend(
        [
            panel(
                5,
                "Which points failed capacity or acceptance checks?",
                (
                    f"min by(profile,capacity,controller,trial)(min_over_time(outsystems_benchmark_slo_pass{{{SELECT}}}[$__range])"
                    f" * min_over_time(outsystems_benchmark_valid{{{SELECT}}}[$__range]))"
                ),
                "short",
                "Zero is an observed failed check; absent series remain missing.",
            ),
            panel(
                6,
                "Where are work units completed, rejected or shed?",
                f"sum by(outcome,profile)(rate(outsystems_benchmark_work_total{{{SELECT}}}[$__rate_interval]))",
                "ops",
                "Generator shedding is separate from remote errors and durable completions.",
            ),
            panel(
                7,
                "How does client p95 latency change through peaks?",
                f"max by(profile,capacity,controller)(outsystems_benchmark_p95_seconds{{{SELECT}}})",
                "s",
                "Nearest-rank work latency includes intended-arrival delay for open-loop work and durable receipt polling.",
            ),
            panel(
                8,
                "Are remote throttling and transport failures driving losses?",
                f"sum by(status)(rate(outsystems_benchmark_http_total{{{SELECT}}}[$__rate_interval]))",
                "reqps",
                "All HTTP attempts, including polling and retries; status classes stay separate from logical work units.",
            ),
        ]
    )
    scaling_panels.append(
        panel(
            9,
            "Which exact accepted points form these comparisons?",
            point("outsystems_benchmark_seconds"),
            "s",
            "Complete profile, trial, controller, client, target and capacity-unit identities remain visible.",
            kind="table",
        )
    )
    scaling_panels[-1]["targets"][0]["instant"] = True
    scaling_panels[-1]["targets"][0]["format"] = "table"
    return scaling_panels, selectors


def pool_view() -> tuple[list[Panel], list[dict[str, object]]]:
    """
    Display every declared service and pool alongside measured resource use.

    Returns:
        tuple[list[Panel], list[dict[str, object]]]: Source-owned panel and selector definitions.
    """
    nodes = [
        variable("cluster", "label_values(outsystems:node_group:info,cluster)"),
        variable("namespace", "label_values(kube_pod_info,namespace)"),
        variable("node_group", 'label_values({__name__=~"outsystems:(expected_node_group:info|node_group:info)"},node_group)'),
        variable("workload_class", 'label_values({__name__=~"outsystems:(expected_node_group:info|node_group:info)"},workload_class)'),
    ]
    pool_panels = [
        panel(
            1,
            "Which node groups have ready capacity?",
            f"outsystems:node_group:ready{{{NODE}}}",
            "short",
            "All declared groups are listed by the variable. An absent observation represents missing or undeployed capacity.",
        ),
        panel(
            2,
            "How much CPU is consumed in each node group?",
            f"outsystems:node_group:cpu_used{{{NODE}}}",
            "cores",
            "Cross-OS kubelet /metrics/resource measurements, deduplicated per container and joined through pod/node metadata.",
        ),
        panel(
            3,
            "How does CPU use compare with allocatable capacity?",
            f"outsystems:node_group:cpu_used{{{NODE}}} / outsystems:node_group:cpu_allocatable{{{NODE}}}",
            "percentunit",
            "Missing resource metrics remain absent; requests and limits have separate meanings.",
        ),
        panel(
            4,
            "How much memory capacity is in use?",
            f"outsystems:node_group:memory_used{{{NODE}}} / outsystems:node_group:memory_allocatable{{{NODE}}}",
            "percentunit",
            "Working set divided by node allocatable memory; control-plane and runtime overhead lie outside container totals.",
        ),
        panel(
            5,
            "Are requested CPU slots constraining placement?",
            f"outsystems:node_group:cpu_requested{{{NODE}}} / outsystems:node_group:cpu_allocatable{{{NODE}}}",
            "percentunit",
            "Includes every service pod with metadata, across default, core, observability, SQL, IIS and load classes.",
        ),
        panel(
            6,
            "Which groups are planned but lack observed nodes?",
            f"outsystems:expected_node_group:info{{{NODE}}} unless on(cluster,node_group) outsystems:node_group:ready{{{NODE}}}",
            "short",
            (
                "Expected inventory is configuration evidence. This panel reports missing observation "
                "rather than a measured throughput of zero."
            ),
            kind="table",
        ),
        panel(
            7,
            "How are application replica counts changing?",
            (
                "max by(cluster,namespace,deployment)(kube_deployment_status_replicas_available{"
                'cluster=~"${cluster:regex}",namespace=~"${namespace:regex}"})'
            ),
            "short",
            "IIS and optional queued read/write/collector deployments. The managed SQL writer remains one StatefulSet replica.",
        ),
        panel(
            8,
            "How much disk traffic does each node group handle?",
            f"outsystems:node_group:disk_bytes_per_second{{{NODE}}}",
            "Bps",
            (
                "Linux node-exporter disk observations. Windows/container I/O needs the corresponding "
                "exporter; absence is an explicit coverage gap."
            ),
        ),
    ]
    pool_panels.extend(
        [
            panel(
                9,
                "How much CPU does each service use?",
                f'outsystems:service:cpu_used{{{NODE},namespace=~"${{namespace:regex}}"}}',
                "cores",
                "Observed pod labels identify every deployed service; undeployed entries remain in the separate expected inventory.",
            ),
            panel(
                10,
                "How much memory does each service use?",
                f'outsystems:service:memory_used{{{NODE},namespace=~"${{namespace:regex}}"}}',
                "bytes",
                "Container working sets summed by observed service, including platform controllers and the generator.",
            ),
            panel(
                11,
                "Which services are declared but lack matching observed pod labels?",
                (
                    'outsystems:expected_service:info{cluster=~"${cluster:regex}"} unless on(cluster,service) '
                    'outsystems:service:pod_info{cluster=~"${cluster:regex}"}'
                ),
                "short",
                "External dependencies, provider-managed Gateway and pending deployments remain explicitly visible.",
                kind="table",
            ),
        ]
    )
    pool_panels.extend(
        [
            panel(
                12,
                "How much network traffic crosses each node group?",
                f"outsystems:node_group:network_bytes_per_second{{{NODE}}}",
                "Bps",
                "Measured interface counters from Linux and the optional Windows exporter.",
            ),
            panel(
                13,
                "How many completed pipeline units correspond to a used CPU core?",
                (
                    "sum by(cluster)(rate("
                    'outsystems_benchmark_work_total{outcome=~"read|complete"}[$__rate_interval])) / on('
                    "cluster) group_right() avg_over_time(outsystems:node_group:cpu_used{"
                    f"{NODE}"
                    "}[$__rate_interval])"
                ),
                "short",
                (
                    "Whole-pipeline completed units/s divided by each selected group's observed CPU cores. "
                    "Read alongside generator shedding and service-specific capacity."
                ),
            ),
            panel(
                14,
                "How many completed pipeline units correspond to a used GiB?",
                (
                    "sum by(cluster)(rate("
                    'outsystems_benchmark_work_total{outcome=~"read|complete"}[$__rate_interval])) / on('
                    "cluster) group_right() (avg_over_time(outsystems:node_group:memory_used{"
                    f"{NODE}"
                    "}[$__rate_interval])/1073741824)"
                ),
                "short",
                "Whole-pipeline completed units/s divided by the selected group's observed working-set GiB.",
            ),
        ]
    )
    return pool_panels, nodes


def traffic_view() -> list[Panel]:
    """
    Project observed edges and admitted node latencies into Grafana node-graph frames.

    Returns:
        list[Panel]: Source-owned panel and selector definitions.
    """
    edge_buckets = edge_rates("outsystems_edge_seconds_bucket", "cluster,stack,le,source,target")
    edge_quantile = f"histogram_quantile(0.95,({edge_buckets}))"
    edge_expr = (
        f'label_join(label_join(label_join({edge_quantile},"id","/","cluster","stack","source","target"),'
        '"source","/","cluster","stack","source"),"target","/","cluster","stack","target")'
    )
    node_buckets = edge_rates("outsystems_server_seconds_bucket", "cluster,stack,le,service")
    # Every observed edge endpoint needs a node; unknown admitted time remains NaN rather than zero.
    edge_counts = edge_rates("outsystems_edge_seconds_count", "cluster,stack,source,target")
    presence = (
        f'group by(cluster,stack,service)(label_replace(({edge_counts}),"service","$1","source","(.+)") '
        f'or label_replace(({edge_counts}),"service","$1","target","(.+)")) * NaN'
    )
    node_values = f"histogram_quantile(0.95,({node_buckets})) or on(cluster,stack,service) ({presence})"
    node_expr = f'label_join(label_join(({node_values}),"id","/","cluster","stack","service"),"title","","service")'

    graph = panel(
        1,
        "Traffic map: which measured boundaries dominate p95 latency?",
        edge_expr,
        "s",
        (
            "Edges represent client-observed HTTP, reported admitted application time or measured "
            "SQL/dependency time. Nested spans overlap; summing them overcounts end-to-end latency. "
            "Missing instrumentation creates missing edges."
        ),
        kind="nodeGraph",
    )
    graph["gridPos"] = {"x": 0, "y": 0, "w": 24, "h": 16}
    graph["targets"] = [
        {"refId": "edges", "expr": edge_expr, "instant": True, "format": "table"},
        {"refId": "nodes", "expr": node_expr, "instant": True, "format": "table"},
    ]
    graph["transformations"] = [
        {"id": "renameByRegex", "options": {"regex": "^Value$", "renamePattern": "mainstat"}},
        {"id": "filterFieldsByName", "options": {"include": {"names": ["id", "source", "target", "title", "mainstat"]}}},
    ]
    graph["fieldConfig"] = {
        "defaults": {
            "unit": "s",
            "mappings": [{"type": "special", "options": {"match": "nan", "result": {"text": "Unmeasured"}}}],
        },
        "overrides": [],
    }
    graph["options"] = {"nodes": {"mainStatUnit": "s"}, "edges": {"mainStatUnit": "s"}}
    edge_panels = [
        graph,
        panel(
            3,
            "How does boundary p95 change over time?",
            f"histogram_quantile(0.95,({edge_buckets}))",
            "s",
            "Every edge is measured at its stated boundary; this map measures service relationships rather than geography.",
        ),
        panel(
            4,
            "Which boundaries report failures?",
            edge_rates("outsystems_edge_seconds_count", "cluster,stack,source,target,outcome"),
            "reqps",
            "Attempt outcomes include transport and HTTP failures. Business outcomes are shown in the scaling dashboard.",
        ),
        panel(
            5,
            "How much server-timing evidence reached the client?",
            'outsystems_benchmark_timing_headers{cluster=~"${cluster:regex}",stack=~"${stack:regex}"}',
            "short",
            "Supported headers versus all observed attempts; partial evidence remains visible.",
        ),
        panel(
            6,
            "Does the observed IIS SQL allocation remain within its pod budget?",
            'outsystems_benchmark_sql_budget_evidence{cluster=~"${cluster:regex}",stack=~"${stack:regex}"}',
            "short",
            (
                "Valid, violation and unknown populations. This checks reported worker budgets, while "
                "native lifecycle tests establish lease bounds."
            ),
        ),
    ]
    for p in edge_panels[1:]:
        p["gridPos"]["y"] += 7
    return edge_panels
