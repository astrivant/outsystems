# Lab infrastructure

<!-- toc:start -->
**Table of contents**

- [Lab infrastructure](#lab-infrastructure)
<!-- toc:end -->

The cluster and platform have separate state and ownership boundaries. The project foundation supplies the existing GCS bucket, Shared VPC attachment, private ranges and short-lived deployment identities.

| Root | State prefix | Responsibility |
| --- | --- | --- |
| `projects/lab/cluster` | `outsystems/lab/cluster` | Regional GKE, independent role pools and private network attachment |
| `projects/lab/platform` | `outsystems/lab/platform` | CRD/bootstrap releases, namespaced applications and dashboard ConfigMaps |

Run formatting and mocked tests locally with the pinned Terraform version. Remote `init` takes its bucket from protected foundation outputs. Keep state, plans and credentials outside Git. Remote apply requires a reviewed signed `v*` tag, protected-environment approval, an approved cost window and the exact reviewed plan. Destruction is a separate operation.

The default declaration disables the lab. SQL read and write pools have independent limits. A primary stays singular; readable members require an established replication topology and their own PVCs. Each enabled role has its own placement class.
