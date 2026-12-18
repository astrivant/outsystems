# Observability

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Namespace ownership](#namespace-ownership)
  - [Observability](#observability-1)
<!-- toc:end -->

Enable the locked monitoring dependency, dashboards and recording rules in the existing monitoring release. Controller and exporter placement uses the declared observability node class.

The canonical values file is [`values-observability.yaml`](../values-observability.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[load studies guide](../../../../docs/load-studies.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Namespace ownership

| Name                | Description                                         | Value   |
| ------------------- | --------------------------------------------------- | ------- |
| `namespaces.create` | Reuse namespaces retained by the controller release | `false` |

### Observability

| Name                            | Description                                                                           | Value  |
| ------------------------------- | ------------------------------------------------------------------------------------- | ------ |
| `monitoring.enabled`            | Render IIS ServiceMonitors after Prometheus operator CRDs are available               | `true` |
| `monitoring.dashboards.enabled` | Provision source-generated scaling, pool-capacity and measured traffic-map dashboards | `true` |
| `monitoring.rules.enabled`      | Install topology and cross-OS resource recording rules                                | `true` |
| `kube-prometheus-stack`         | Observability settings for kube-prometheus-stack.                                     | `{}`   |

This table is generated from the canonical values annotations.
