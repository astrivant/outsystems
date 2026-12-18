# OutSystems platform releases

<!-- toc:start -->
**Table of contents**

- [Deployment frontiers](#deployment-frontiers)
- [Authentication and inputs](#authentication-and-inputs)
- [Local verification](#local-verification)
<!-- toc:end -->

This root owns Helm releases inside the existing outsystems cluster. The cluster root
owns GKE and its node pools; Cloud owns the project, registry, IAM and Shared VPC.
Each uses its own protected GCS state prefix. The platform prefix is
`outsystems/platform`.

## Deployment frontiers

| Phase | Releases | Readiness boundary |
| --- | --- | --- |
| `crds` | one `outsystems-crds-<definition suffix>` release per CRD | Helm waits for the compiled definitions to become Established |
| `controllers` | CRD owners, then `controllers` | Admission, metrics and certificate controller Deployments become ready |
| `workloads` | CRD owners, controllers, then `application` | Runtime references, SQL initialization and workload readiness complete |

`enabled` defaults to false. Each later release depends on its real predecessor,
so reverse teardown removes application and controller releases before CRD release owners.
The CRD compiler owns retention annotations in its generated bundle. Individual
charts keep release records bounded; the measured largest leaf payload proxy is
386,764 bytes for the currently locked definitions.

The CRD receipt binds `files/crds.yaml` to its SHA-256 digest, namespace and
controller release name. Those identities also select conversion-webhook Service
references. Recompile the bundle when changing either identity. The root refuses
a mismatched receipt before installing a release. Compile the locked inputs with
`poetry run python -m scripts.crds`; the [bootstrap guide](../../../../docs/crd-bootstrap.md)
describes artifact ownership, validation dialects and retained CRD data. Protected
plan/apply admission remains a separate deployment stage.

Controller and runtime value overlays keep child CRD installers disabled. Runtime
values also keep controller dependencies disabled, preserving separate release
owners even when an earlier override enables a dependency. The chart's core
reference profile places the selected controllers on Linux core capacity.

## Authentication and inputs

The root reads the existing cluster through the Google provider API and uses its
IAM-authenticated DNS endpoint. Helm invokes `gke-gcloud-auth-plugin` with
`--use_application_default_credentials`. This native mode refreshes ADC tokens
without its on-disk token cache. Install the plugin through the Google Cloud SDK;
the admitted pipeline supplies short-lived federated ADC rather than a node key.

Supply `project_id`, `region` and `cluster_name` from the protected foundation and
cluster receipts. Supply `crd_bundle_path` and `crd_manifest_sha256` from the checked
CRD bundle. Supply `crd_bundle_sha256` from the independently compiled receipt
digest; it binds all artifact hashes and the exact file inventory. `namespace` and `release_names` are configurable and must match that
bundle. `controllers` independently selects KEDA, ESO and Sealed Secrets.

`controller_values` and `workload_values` contain YAML configuration and Secret
references. Terraform persists these values in its protected state. Keep actual
passwords, signing keys and the vault bootstrap token in the established secret
custody path; ESO resolves runtime references in the cluster.

## Local verification

From the repository root, after installing the pinned Poetry and Terraform tools:

```bash
poetry sync
poetry run python -m scripts.check terraform
```

This validates both modules, both deployment roots and the consolidated
`tests/terraform/` root, then runs seventeen mock plans. The
platform cases exercise disabled admission, every deployment frontier, digest and
conversion-service binding, runtime values and single-owner CRD composition.
Actual conversion, TLS, external-secret synchronization and workload readiness
remain live deployment acceptance checks.
