# Chart configuration references

<!-- toc:start -->
**Table of contents**

- [Core controllers](#core-controllers)
- [Owned workload properties](#owned-workload-properties)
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
