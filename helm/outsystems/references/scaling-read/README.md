# Fixed-capacity read studies

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Fixed-capacity read studies](#fixed-capacity-read-studies-1)
<!-- toc:end -->

Freeze the read tier at one capacity coordinate and enable a bounded strong-scaling Job. Set read replicas, maximum replicas and load capacity together; supply the immutable load image and protected configuration Secret.

The canonical values file is [`values-scaling-read.yaml`](../values-scaling-read.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[load studies guide](../../../../docs/load-studies.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Fixed-capacity read studies

| Name                            | Description                                                                        | Value  |
| ------------------------------- | ---------------------------------------------------------------------------------- | ------ |
| `workloads.enabled`             | Render workload resources after controllers and CRDs are ready                     | `true` |
| `monitoring.enabled`            | Render IIS ServiceMonitors after Prometheus operator CRDs are available            | `true` |
| `iis.surge`                     | Maximum rollout surge per tier                                                     | `0`    |
| `iis.connectionPool`            | Total SQL connection budget shared across the pod worker processes                 | `8`    |
| `iis.resources.requests.cpu`    | Fixed-capacity read studies settings for iis.resources.requests.cpu.               | `""`   |
| `iis.resources.requests.memory` | Fixed-capacity read studies settings for iis.resources.requests.memory.            | `""`   |
| `iis.resources.limits.cpu`      | Fixed-capacity read studies settings for iis.resources.limits.cpu.                 | `""`   |
| `iis.resources.limits.memory`   | Fixed-capacity read studies settings for iis.resources.limits.memory.              | `""`   |
| `iis.read.replicas`             | Initial read replicas                                                              | `1`    |
| `iis.read.maxReplicas`          | Read-only HPA ceiling                                                              | `1`    |
| `iis.write.replicas`            | Initial write replicas                                                             | `1`    |
| `iis.write.maxReplicas`         | Write-only HPA ceiling                                                             | `1`    |
| `iis.runtime.admission.mode`    | pid adjusts application request slots; static holds the configured initial slots   | `""`   |
| `iisAutoscaling.mode`           | hpa uses native resource scaling; keda renders mutually exclusive ScaledObjects    | `""`   |
| `load.enabled`                  | Create one explicitly selected, bounded benchmark Job and retained report storage  | `true` |
| `load.profile`                  | Profile basename from files/load                                                   | `""`   |
| `load.studyId`                  | Comparison family shared across capacity points and distinct across configurations | `""`   |
| `load.controller`               | Expected static or pid server mode; observed headers verify the label              | `""`   |
| `load.target`                   | Logical gateway, iis or api endpoint alias for measured edge attribution           | `""`   |
| `load.capacity`                 | Declared capacity coordinate verified through the configured Prometheus query      | `1`    |

This table is generated from the canonical values annotations.
