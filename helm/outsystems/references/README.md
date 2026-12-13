# Chart configuration references

<!-- toc:start -->
**Table of contents**

- [Core controllers](#core-controllers)
- [Owned workload properties](#owned-workload-properties)
- [Adaptive IIS pools and replica scaling](#adaptive-iis-pools-and-replica-scaling)
- [Observability and fixed-capacity studies](#observability-and-fixed-capacity-studies)
- [Queued API and collectors](#queued-api-and-collectors)
<!-- toc:end -->

These profiles select a supported phase while the parent chart keeps each
component independently enableable. Restore `Chart.lock` before rendering them.

## Core controllers

`values-controllers.yaml` installs KEDA, ESO and Sealed Secrets on the Ubuntu
`core` class. ESO and KEDA use two replicas for each supported controller role;
leader election stays enabled where the upstream controller owns it. The core
node pool has an independent low-cost floor of one; host-failure capacity requires
a reviewed floor of at least two.

Prerequisites are the separately bootstrapped, Established CRDs and approved
cluster ownership. The deployment command retains that single CRD owner:

```bash
helm upgrade --install controllers helm/outsystems \
  --namespace platform-system --create-namespace \
  --values helm/outsystems/references/values-controllers.yaml \
  --skip-crds --wait --timeout 15m
```

This profile leaves application workloads and monitoring disabled. Admission and
metrics callbacks use the foundation's private control-plane listener contract.
The native application/SQL secrets are synchronized in their own later phase.

## Owned workload properties

`values-property-tests.yaml` supplies a synthetic immutable IIS image reference
for render-only capacity tests. Its example domain stays inside test inputs.
The actual paid rollout uses verified private image digests from its admitted
release and encrypted runtime configuration.

`values-backups.yaml` is a synthetic SQL/recovery profile for chart validation.
Replace its reserved registry and account examples through protected deployment
values. See [database recovery](../../../docs/database-recovery.md).

## Adaptive IIS pools and replica scaling

`values-pid-keda.yaml` enables per-worker PID request admission, independent
read/write latency objectives, KEDA ScaledObjects and ServiceMonitors. Supply the
verified workload image and protected deployment inputs in your environment's
values file. Install the controllers first through their existing release; apply
this profile to the workload release so their ownership stays separate.

The active-slot ceiling remains each worker's share of the pod SQL budget.
`iis.runtime.admission.mode: static` provides the fixed-pool comparison. See
[adaptive concurrency](../../../docs/adaptive-concurrency.md) for the feedback law,
resource limits, metric scope and local verification commands, and
[CRD bootstrap](../../../docs/crd-bootstrap.md) for definition ownership and the
values switches that create custom resources.

## Observability and fixed-capacity studies

`values-observability.yaml` enables the locked monitoring dependency, generated
dashboards and recording rules. Apply it through the existing monitoring release.
`values-windows-io.yaml` optionally enables its upstream HostProcess exporter for
Windows disk/network counters. Review those node privileges separately.

`values-scaling-read.yaml` freezes the read tier for a measured point and enables
one bounded Job. It preserves the SQL ceiling through four single-core read replicas
by using eight connections per pod, one write replica and zero surge. Set read replicas,
read maximum replicas and load capacity together. Supply the immutable image and
configuration Secret through protected deployment values. For the fixed-pool comparison,
select `static` in both runtime and load controller settings.

The [load-study guide](../../../docs/load-studies.md) defines the twelve source profiles,
weak/strong math, service/node-group coverage, safe write fixtures and manual commands.

## Queued API and collectors

[`values-queued.yaml`](values-queued.yaml) renders three Linux services on the
`sql-services` pool alongside the IIS storefront. It shows independent read,
write-admission and collector scaling, private metrics, dependency egress and the
combined SQL budget. Its endpoints, image digests and Secret names are synthetic.
The [runtime guide](../../../services/api/README.md) defines the protected input
contract and the existing Kafka/Dragonfly prerequisites.
