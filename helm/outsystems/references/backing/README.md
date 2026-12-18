# Queued backing services

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Queued backing services](#queued-backing-services-1)
<!-- toc:end -->

Enable a three-member Kafka quorum and a two-pod Dragonfly primary/replica through
pinned operators. Same-namespace Secret references supply client TLS and cache
authentication; those inputs are delivered separately from this synthetic profile.

The canonical profile is [`values-backing.yaml`](../values-backing.yaml).
Install its separately owned CRDs and operators before applying the backing
custom resources, then initialize topics and verify readiness before enabling
queued traffic. See [CRD bootstrap](../../../../docs/crd-bootstrap.md) and
[delivery acceptance](../../../../docs/delivery.md) for phase ordering and checks.

## Parameters

### Queued backing services

| Name                         | Description                                                                      | Value  |
| ---------------------------- | -------------------------------------------------------------------------------- | ------ |
| `workloads.enabled`          | Render application and backing resources after the controller phase              | `true` |
| `iis.image`                  | Synthetic immutable IIS image for source rendering                               | `""`   |
| `sql.connectionBudget`       | Reviewed ceiling shared by all application SQL users                             | `128`  |
| `queued.enabled`             | Install queued APIs and collectors                                               | `true` |
| `queued.image`               | Synthetic immutable queued-runtime image                                         | `""`   |
| `queued.read.secret`         | Existing protected read-runtime configuration Secret                             | `""`   |
| `queued.write.secret`        | Existing protected write-runtime configuration Secret                            | `""`   |
| `queued.collector.secret`    | Existing protected collector configuration Secret                                | `""`   |
| `queued.dependencyEgress`    | Explicit same-namespace broker/cache and SQL network destinations                | `[]`   |
| `backing.enabled`            | Install the operator-managed quorum and primary/replica cache                    | `true` |
| `backing.kafka.image`        | Replace the synthetic digest with a reviewed Strimzi Kafka image                 | `""`   |
| `backing.cache.image`        | Replace the synthetic digest with a reviewed Dragonfly server image              | `""`   |
| `backing.controlPlaneEgress` | Replace the documentation-only API CIDR with the selected control-plane endpoint | `[]`   |

This table is generated from the canonical values annotations.
