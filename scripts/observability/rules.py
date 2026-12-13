"""
Compile declared pool coverage and observed cross-OS resource recording rules.
"""

from __future__ import annotations

import json
import re

from scripts.crds.compiler import mapping


def build_rules(pools: dict[str, object], inventory: dict[str, object]) -> dict[str, object]:
    """
    Compile resource and coverage rules from explicit source-owned declarations.

    Args:
        pools (dict[str, object]): Canonical Terraform pool inventory.
        inventory (dict[str, object]): Logical service delivery inventory.

    Returns:
        dict[str, object]: Prometheus recording-rule groups preserving undeployed entries.

    Raises:
        ValueError: The service inventory has another shape.
    """
    records: list[dict[str, object]] = []
    for name, value in sorted(pools.items()):
        pool = mapping(value)
        records.append(
            {
                "record": "outsystems:expected_node_group:info",
                "expr": "vector(1)",
                "labels": {"node_group": name, "workload_class": pool["class"], "os": pool["os"]},
            }
        )
    node_info = (
        "label_replace(label_replace(label_replace(max by(cluster,node,label_cloud_google_com_gke_n"
        "odepool,label_outsystems_astrivant_com_class,label_kubernetes_io_os)(kube_node_labels{labe"
        'l_cloud_google_com_gke_nodepool!=""}),"node_group","$1","label_cloud_google_com_gke_nodepo'
        'ol","(.+)"),"workload_class","$1","label_outsystems_astrivant_com_class","(.+)"),"os","$1"'
        ',"label_kubernetes_io_os","(.+)")'
    )
    join = " * on(cluster,node) group_left(node_group,workload_class,os) outsystems:node_group:info"
    pod_join = " * on(cluster,namespace,pod) group_left(node) max by(cluster,namespace,pod,node)(kube_pod_info)" + join
    computed = {
        "outsystems:node_group:info": node_info,
        "outsystems:node_group:ready": (
            "sum by(cluster,node_group,workload_class,os)((max "
            'by(cluster,node)(kube_node_status_condition{condition="Ready",status="true"}) == 1)'
        )
        + join
        + ")",
        "outsystems:node_group:cpu_allocatable": (
            'sum by(cluster,node_group,workload_class,os)(max by(cluster,node)(kube_node_status_allocatable{resource="cpu"})'
        )
        + join
        + ")",
        "outsystems:node_group:memory_allocatable": (
            'sum by(cluster,node_group,workload_class,os)(max by(cluster,node)(kube_node_status_allocatable{resource="memory"})'
        )
        + join
        + ")",
        "outsystems:node_group:cpu_used": (
            "sum by(cluster,node_group,workload_class,os)(max by(cluster,namespace,pod,container)(rate("
            'container_cpu_usage_seconds_total{metrics_path="/metrics/resource",container!=""}[1m]))'
        )
        + pod_join
        + ")",
        "outsystems:node_group:memory_used": (
            "sum by(cluster,node_group,workload_class,os)(max by(cluster,namespace,pod,container)(conta"
            'iner_memory_working_set_bytes{metrics_path="/metrics/resource",container!=""})'
        )
        + pod_join
        + ")",
        "outsystems:node_group:cpu_requested": (
            "sum by(cluster,node_group,workload_class,os)(max "
            'by(cluster,namespace,pod,container)(kube_pod_container_resource_requests{resource="cpu"})'
        )
        + pod_join
        + ")",
    }
    services = inventory["services"]
    if not isinstance(services, list):
        raise ValueError("Service inventory requires a list of objects")
    for value in services:
        service = mapping(value)
        records.append(
            {
                "record": "outsystems:expected_service:info",
                "expr": "vector(1)",
                "labels": {"service": service["name"], "workload_class": service["class"], "delivery": service["delivery"]},
            }
        )
    common = "cluster,namespace,pod,label_app_kubernetes_io_name,label_app_kubernetes_io_component"
    iis_labels = 'kube_pod_labels{label_app_kubernetes_io_name="iis"}'
    iis_info = f'label_replace(max by({common})({iis_labels}),"service","iis-$1","label_app_kubernetes_io_component","(.+)")'
    # Service aliases are explicit inventory data, bound to observed upstream/owned pod labels.
    alias_groups = {str(mapping(value)["name"]): mapping(value)["pod_names"] for value in services if "pod_names" in mapping(value)}
    alias_expressions: list[str] = []
    names: list[str] = []
    for name, aliases in alias_groups.items():
        if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
            raise ValueError("Service pod_names requires explicit strings")
        pattern = "|".join(re.escape(str(alias)) for alias in aliases)
        names.extend(str(alias) for alias in aliases)
        selected = f"kube_pod_labels{{label_app_kubernetes_io_name=~{json.dumps(pattern)}}}"
        alias_expressions.append(f'label_replace(max by({common})({selected}),"service","{name}","label_app_kubernetes_io_name",".*")')
    if len(names) != len(set(names)):
        raise ValueError("A pod name requires one logical service owner")
    excluded = "|".join(re.escape(name) for name in names)
    other_labels = (
        'kube_pod_labels{label_app_kubernetes_io_name!="",label_app_kubernetes_io_name!="iis",'
        f"label_app_kubernetes_io_name!~{json.dumps(excluded)}}}"
    )
    other_info = f'label_replace(max by({common})({other_labels}),"service","$1","label_app_kubernetes_io_name","(.+)")'
    owners = " or ".join([iis_info, other_info, *alias_expressions])
    service_info = f"({owners}) * on(cluster,namespace,pod) group_left(node) max by(cluster,namespace,pod,node)(kube_pod_info)"
    computed["outsystems:service:pod_info"] = service_info
    for resource, source in {
        "cpu_used": (
            "max by(cluster,namespace,pod,container)(rate(container_cpu_usage_seconds_total{metrics_pat"
            'h="/metrics/resource",container!=""}[1m]))'
        ),
        "memory_used": (
            'max by(cluster,namespace,pod,container)(container_memory_working_set_bytes{metrics_path="/metrics/resource",container!=""})'
        ),
    }.items():
        computed[f"outsystems:service:{resource}"] = (
            f"sum by(cluster,namespace,service,node_group,workload_class,os)({source} "
            f"* on(cluster,namespace,pod) group_left(service,node) outsystems:service:pod_info{join})"
        )
    for name, linux, windows in (
        ("disk_bytes_per_second", "node_disk_read_bytes_total", "windows_logical_disk_read_bytes_total"),
        ("network_bytes_per_second", "node_network_receive_bytes_total", "windows_net_bytes_received_total"),
    ):
        second_linux = "node_disk_written_bytes_total" if name.startswith("disk") else "node_network_transmit_bytes_total"
        second_windows = "windows_logical_disk_write_bytes_total" if name.startswith("disk") else "windows_net_bytes_sent_total"
        source = (
            "(sum by(cluster,node)(rate("
            f"{linux}"
            "[1m])+rate("
            f"{second_linux}"
            "[1m])) or sum by(cluster,node)(rate("
            f"{windows}"
            "[1m])+rate("
            f"{second_windows}"
            "[1m])))"
        )
        computed[f"outsystems:node_group:{name}"] = f"sum by(cluster,node_group,workload_class,os)({source}{join})"
    records.extend({"record": name, "expr": expr} for name, expr in computed.items())
    rules: dict[str, object] = {"groups": [{"name": "outsystems-pool-capacity", "interval": "15s", "rules": records}]}
    return rules
