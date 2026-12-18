# OutSystems infrastructure

<!-- toc:start -->
**Table of contents**

- [OutSystems infrastructure](#outsystems-infrastructure)
  - [Foundation network contract](#foundation-network-contract)
<!-- toc:end -->

The cluster and [platform](projects/outsystems/platform/README.md) have separate state and ownership boundaries. The project foundation supplies the existing GCS bucket, Shared VPC attachment, private ranges and short-lived deployment identities.

| Root | State prefix | Responsibility |
| --- | --- | --- |
| `projects/outsystems/cluster` | `outsystems/cluster` | Regional GKE, independent role pools and private network attachment |
| `projects/outsystems/platform` | `outsystems/platform` | Ordered releases plus the independent SQL archive bucket and identities |

Run formatting and mocked tests locally with the pinned Terraform version. Remote `init` takes its bucket from protected foundation outputs. Keep state, plans and credentials outside Git. Remote apply requires a reviewed signed `v*` tag, protected-environment approval, an approved cost window and the exact reviewed plan. Destruction is a separate operation.

The default declaration keeps deployment disabled. SQL read and write pools have independent limits. A primary stays singular; readable members require an established replication topology and their own PVCs. Each enabled role has its own placement class.

## Foundation network contract

The protected delivery payload supplies `cluster.network_tag_prefix` for the
Terraform input of the same name and `iis.port` for the Helm listener. These
values bind workload node tags and listeners to the foundation's explicit
Shared VPC Gateway firewall rules. Apply both halves together when changing a
listener. Reader and writer IIS roles have separate tags; SQL nodes remain outside
the Gateway target set.

The platform root exposes `backups_enabled` and `backup_configuration`. See the
[archive module](modules/backups/README.md) and [restore procedure](../docs/database-recovery.md)
for scoped identities, retained chains and protected output delivery.
