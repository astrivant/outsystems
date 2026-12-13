# Adaptive IIS pools and replica scaling

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Adaptive IIS pools and replica scaling](#adaptive-iis-pools-and-replica-scaling-1)
<!-- toc:end -->

Enable bounded PID admission inside each IIS worker and independent KEDA replica scaling outside it. Controller installation precedes this workload profile; the combined SQL connection ceiling remains authoritative.

The canonical values file is [`values-pid-keda.yaml`](../values-pid-keda.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[adaptive concurrency guide](../../../../docs/adaptive-concurrency.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Adaptive IIS pools and replica scaling

| Name                                    | Description                                                                      | Value  |
| --------------------------------------- | -------------------------------------------------------------------------------- | ------ |
| `workloads.enabled`                     | Render workload resources after controllers and CRDs are ready                   | `true` |
| `iis.runtime.admission.mode`            | pid adjusts application request slots; static holds the configured initial slots | `""`   |
| `iis.runtime.admission.minimum`         | Minimum request slots per worker, within its SQL share                           | `1`    |
| `iis.runtime.admission.initial`         | Initial request-slot hint capped by the worker SQL share                         | `2`    |
| `iis.runtime.admission.maximumStep`     | Maximum slot change per feedback window, capped by the SQL share                 | `1`    |
| `iis.runtime.admission.queueLimit`      | Maximum owned FIFO waiters per worker                                            | `128`  |
| `iis.runtime.admission.intervalSeconds` | Minimum feedback sample interval                                                 | `1`    |
| `iis.read.targetLatencyMilliseconds`    | PID mean admitted read-latency objective in milliseconds                         | `250`  |
| `iis.write.targetLatencyMilliseconds`   | PID mean admitted write-latency objective in milliseconds                        | `500`  |
| `iisAutoscaling.mode`                   | hpa uses native resource scaling; keda renders mutually exclusive ScaledObjects  | `""`   |
| `monitoring.enabled`                    | Render IIS ServiceMonitors after Prometheus operator CRDs are available          | `true` |

This table is generated from the canonical values annotations.
