# Core controllers

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Core controllers](#core-controllers-1)
<!-- toc:end -->

Install the pinned KEDA, External Secrets and Sealed Secrets controllers after their CRDs are Established. Workloads and monitoring stay disabled. The core pool floor controls host-failure capacity independently of replica counts.

The canonical values file is [`values-controllers.yaml`](../values-controllers.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[crd bootstrap guide](../../../../docs/crd-bootstrap.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Core controllers

| Name                    | Description                                                    | Value   |
| ----------------------- | -------------------------------------------------------------- | ------- |
| `workloads.enabled`     | Render workload resources after controllers and CRDs are ready | `false` |
| `keda`                  | Core controllers settings for keda.                            | `{}`    |
| `external-secrets`      | Core controllers settings for external-secrets.                | `{}`    |
| `sealed-secrets`        | Core controllers settings for sealed-secrets.                  | `{}`    |
| `kube-prometheus-stack` | Core controllers settings for kube-prometheus-stack.           | `{}`    |

This table is generated from the canonical values annotations.
