# CRD bootstrap and schema evidence

<!-- toc:start -->
**Table of contents**

- [Compile the locked inputs](#compile-the-locked-inputs)
- [Source and ownership contract](#source-and-ownership-contract)
- [Release size and lifecycle](#release-size-and-lifecycle)
- [Validation dialects](#validation-dialects)
<!-- toc:end -->

The platform installs its locked operator definitions before their controllers
and workload resources. `scripts/crds/` compiles the exact chart archives into
independent Helm charts and a complete served-version schema inventory. The
compiler performs local rendering and public source retrieval. Cluster changes
belong to the separately admitted Terraform deployment.

## Compile the locked inputs

From the repository root, install the locked Poetry environment, Helm and Go.
The exact native versions and Kubernetes source digests live in
[the native tool manifest](../.config/native-tools.json). Restore the committed
Helm dependency lock through the normal verification entrypoint:

```bash
poetry sync
poetry run python -m scripts.check helm
poetry run python -m scripts.crds \
  --namespace platform-system \
  --controller-release controllers
```

The final command writes INFO diagnostics to stderr and a JSON receipt to stdout.
It reports a bundle directory under `.cache/crd-bundles/`, the aggregate manifest
SHA-256, the complete `bundle.json` SHA-256, and definition/schema counts. `--debug` enables diagnostic logging. `--kubernetes-version` selects explicit Helm capabilities; compatibility jobs supply the same patch used by their validators.
Pass the bundle's absolute path as `crd_bundle_path` and its reported digest as
`crd_manifest_sha256`, plus the complete receipt digest as `crd_bundle_sha256`,
to the [platform root](../terraform/projects/outsystems/platform/README.md).
Use the same namespace and controller release in both commands.

## Source and ownership contract

[The CRD source lock](../.config/crd-sources.lock.json) binds every dependency in
`Chart.lock` to its version, archive SHA-256, CRD rendering flags and original
license. Compilation checks those identities before launching Helm. Public license
bytes are bounded, digest-checked and cached under `.cache/crd-licenses/`.
Transport failures and temporary HTTP responses receive at most three attempts,
with one- and two-second backoff; permanent HTTP failures stop immediately.

A bundle contains:

- `bundle.json`: conversion context, source-lock digest, definition owners, served
  GVK mappings and artifact hashes.
- `files/crds.yaml`: the aggregate retained definitions used for provenance checks.
- `charts/<definition hash>/`: one literal-definition chart per independently
  owned CRD, including the original license and source/change notice.
- `schemas/` and `schema-policy.yaml`: each served API version/kind and its exact
  derived resource-schema path.

The compiler preserves upstream definitions, adds the Helm resource-retention
annotation, and rejects duplicate owners or served identities. The current lock
produces 42 definitions and 42 served GVKs. A complete compile checks fresh source
bytes even when a matching derived generation already exists. A changed existing
generation fails rather than replacing the conflicting files. Extra files and
symbolic links also fail admission; Helm receives exactly the compiled inventory.

## Release size and lifecycle

The aggregate manifest is roughly 7.8 MB. Its compressed bytes alone approach
Helm's storage boundary before chart and release metadata are included. Individual
charts keep each release record bounded. The largest current encoded sizing proxy
is 386,764 bytes, against a compiler budget of 768,000 bytes. This proxy models a
minimal Helm record; the deployed release Secret size remains a live acceptance
measurement. Kubernetes limits an individual Secret's data to
[1 MiB](https://kubernetes.io/docs/concepts/configuration/secret/#size-limit).

Terraform verifies the independently supplied complete receipt digest, aggregate
digest, namespace, conversion-service identity and every artifact digest before
release creation. Its exact file-inventory check covers templates, schemas, chart
metadata, licenses and notices as well as manifests. Changed or additional templates
therefore fail the same admission boundary. CRD Helm releases precede
controllers, which precede workload custom resources. Reverse teardown removes
workloads and controllers first. The retention annotation preserves the definitions
and their associated data after release removal; deliberate CRD retirement has a
separate data-review boundary.

## Validation dialects

The safe YAML reader uses YAML 1.2 scalar semantics and retains the standard `=`
scalar found in upstream operator enums. Arbitrary custom tags fail admission.

The native validator is installed from the exact Go module version through Go's
checksum database. Its module build information identifies that version; a source
build's `-v` output can display `development`. Go and module/build caches remain
under `.cache/` and have dedicated CI cache keys.

The default Kubernetes JSON Schema catalog omits the complete CRD resource schema.
The verification gate therefore retrieves the pinned, digest-checked
[Kubernetes apiextensions OpenAPI document](https://github.com/kubernetes/kubernetes/tree/master/api/openapi-spec/v3)
for each exact patch in the [GKE compatibility matrix](../.config/schemas/README.md)
and selects its CRD component through a local reference. The original components
and Apache-2.0 license remain together in the ignored cache. Positive and negative
cases check required fields and types for all retained definitions.

Served-resource schemas retain upstream patterns. Go-based kubeconform evaluates
them with Go regex semantics, including PrometheusRule's case-insensitive pattern;
the test suite exercises both accepted and rejected values. Real rendered ESO
SecretStores and ExternalSecrets also pass their locked served schemas. Kubernetes
structural-schema rules, CEL, conversion webhooks and controller readiness receive
separate live API admission checks during deployment.
