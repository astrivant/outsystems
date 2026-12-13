# Windows disk and network observations

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Windows disk and network observations](#windows-disk-and-network-observations-1)
<!-- toc:end -->

Enable the upstream Windows HostProcess exporter in the monitoring release. Its node-level privileges require separate review from ordinary application containers.

The canonical values file is [`values-windows-io.yaml`](../values-windows-io.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[load studies guide](../../../../docs/load-studies.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Windows disk and network observations

| Name                    | Description                                                               | Value |
| ----------------------- | ------------------------------------------------------------------------- | ----- |
| `kube-prometheus-stack` | Windows disk and network observations settings for kube-prometheus-stack. | `{}`  |

This table is generated from the canonical values annotations.
