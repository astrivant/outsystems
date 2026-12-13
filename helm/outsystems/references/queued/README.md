# Queued API and collectors

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Queued API and collectors](#queued-api-and-collectors-1)
<!-- toc:end -->

Enable separate read, write-admission and collector workloads with private metrics and bounded SQL budgets. Kafka topics, cache readiness and role-specific Secret delivery precede routed traffic. All example endpoints and identities are synthetic.

The canonical values file is [`values-queued.yaml`](../values-queued.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[configuration guide](../../../../docs/configuration.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Queued API and collectors

| Name                      | Description                                                                                 | Value  |
| ------------------------- | ------------------------------------------------------------------------------------------- | ------ |
| `workloads.enabled`       | Render workload resources after controllers and CRDs are ready                              | `true` |
| `iis.image`               | Immutable private Windows image reference including @sha256                                 | `""`   |
| `sql.connectionBudget`    | Reviewed database connection ceiling                                                        | `128`  |
| `gateway.enabled`         | Render GKE-managed Gateway API routing                                                      | `true` |
| `gateway.hostname`        | Delegated public hostname supplied through protected configuration                          | `""`   |
| `gateway.certificateMap`  | Existing Certificate Manager map name                                                       | `""`   |
| `gateway.addressName`     | Existing global static address name                                                         | `""`   |
| `gateway.securityPolicy`  | Existing Cloud Armor security policy name                                                   | `""`   |
| `monitoring.enabled`      | Render IIS ServiceMonitors after Prometheus operator CRDs are available                     | `true` |
| `queued.enabled`          | Enable Linux Kafka admission, cached reads and collectors alongside the IIS static frontend | `true` |
| `queued.image`            | Immutable services/api image including @sha256, shared by API and collector commands        | `""`   |
| `queued.routeTraffic`     | Route the public business API allowlist through the queued services                         | `true` |
| `queued.read.secret`      | Existing namespaced Secret containing complete Settings inputs for the read API             | `""`   |
| `queued.write.secret`     | Existing namespaced Secret containing complete Settings inputs for Kafka write admission    | `""`   |
| `queued.collector.secret` | Existing namespaced Secret containing complete Settings inputs for durable consumers        | `""`   |
| `queued.dependencyEgress` | Explicit NetworkPolicy egress entries for configured SQL, Kafka and Dragonfly targets       | `[]`   |

This table is generated from the canonical values annotations.
