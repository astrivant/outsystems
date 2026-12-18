# Database archive configuration

<!-- toc:start -->
**Table of contents**

- [Parameters](#parameters)
  - [Database archive configuration](#database-archive-configuration-1)
<!-- toc:end -->

Select a synthetic SQL and archive profile for rendering. The deployed workload uses a separate archive bucket, scoped identity and verified recovery image. The six-hour CronJob schedule stays configurable.

The canonical values file is [`values-backups.yaml`](../values-backups.yaml).
Apply it after chart defaults and before your environment's protected overrides.
Restore the committed chart dependency lock before rendering. The
[database recovery guide](../../../../docs/database-recovery.md)
defines prerequisites, commands and acceptance evidence.

## Parameters

### Database archive configuration

| Name                              | Description                                                 | Value  |
| --------------------------------- | ----------------------------------------------------------- | ------ |
| `sql.enabled`                     | Install the persistent single-writer SQL service            | `true` |
| `sql.acceptEula`                  | Explicit operator acceptance of Microsoft's SQL Server EULA | `true` |
| `sql.image`                       | Immutable Linux x86-64 SQL Server image including @sha256   | `""`   |
| `backups.image`                   | Immutable private backup worker image including @sha256     | `""`   |
| `backups.storage.bucket`          | Dedicated Terraform-created private archive bucket          | `""`   |
| `backups.serviceAccount.gcpEmail` | Keyless Google service-account identity from Terraform      | `""`   |

This table is generated from the canonical values annotations.
