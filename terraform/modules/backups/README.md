# Database archive infrastructure

<!-- toc:start -->
**Table of contents**

- [Database archive infrastructure](#database-archive-infrastructure)
<!-- toc:end -->

This module owns the SQL recovery bucket and two keyless workload identities.
The OutSystems platform root enables it through `backups_enabled`, independently
of the foundation-owned Terraform state bucket.

| Input | Purpose |
| --- | --- |
| `enabled` | Explicit resource admission; the reusable module defaults to false |
| `project_id`, `location` | Existing protected workload project and storage region |
| `namespace` | Namespace hosting the backup and restore service accounts |
| `configuration.bucket_name` | Optional independent archive bucket name |
| `configuration.prefix` | Isolated full/log recovery chain |
| `configuration.dumper_service_account` | Kubernetes publisher identity |
| `configuration.restore_service_account` | Kubernetes read-only restore identity |
| `configuration.identity_prefix` | Prefix for the two Google service accounts |

`workload_values` and `restore_values` are sensitive outputs. They depend on the
matching IAM bindings. The platform root appends the publisher values after the
supplied application values; protected project-specific bindings remain outside
Git. The caller supplies the immutable worker image through Helm values.

The bucket uses STANDARD storage, uniform access, enforced public-access
prevention, versioning, `force_destroy = false` and `prevent_destroy = true`.
Archive and manifest objects are create-once. Publisher mutation is limited to
its exact checkpoint object. The restore principal can read its configured
prefix. SQL credentials remain existing Kubernetes Secret references.

See [database recovery](../../../docs/database-recovery.md) for chain continuity,
interruption handling, manual restore and cost-bearing deployment boundaries.
