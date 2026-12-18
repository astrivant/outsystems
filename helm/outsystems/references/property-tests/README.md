# Owned workload properties

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Owned workload properties](#owned-workload-properties-1)
<!-- toc:end -->

Supply a reserved synthetic immutable IIS image for render-only schema and capacity checks. Live image digests and Secret references arrive through protected environment overrides.

The canonical values file is [`values-property-tests.yaml`](../values-property-tests.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[delivery guide](../../../../docs/delivery.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Owned workload properties

| Name                | Description                                                    | Value  |
| ------------------- | -------------------------------------------------------------- | ------ |
| `workloads.enabled` | Render workload resources after controllers and CRDs are ready | `true` |
| `iis.image`         | Immutable private Windows image reference including @sha256    | `""`   |

This table is generated from the canonical values annotations.
