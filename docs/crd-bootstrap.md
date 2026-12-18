# CRD bootstrap and schema evidence

<!-- toc:start -->
**Table of contents**

- [Native chart and custom resources](#native-chart-and-custom-resources)
- [Compile the locked inputs](#compile-the-locked-inputs)
- [Source and ownership contract](#source-and-ownership-contract)
- [Release size and lifecycle](#release-size-and-lifecycle)
- [Validation dialects](#validation-dialects)
<!-- toc:end -->

The chart ships 53 native definitions under `helm/outsystems/crds/`. Helm registers
them before controller and custom-resource templates. The existing Terraform path
retains separately owned CRD releases and passes `skip_crds=true` to the parent chart. `scripts/crds/` compiles the exact chart archives into
independent Helm charts and a complete served-version schema inventory. The
compiler performs local rendering and public source retrieval. Cluster changes
belong to the separately admitted Terraform deployment.

## Native chart and custom resources

Native CRDs are literal manifests. Helm installs them before templates; `--skip-crds`
selects an existing definition owner. Values control custom-resource instances:

| Values | Rendered resources |
| --- | --- |
| `iisAutoscaling.mode: keda` with workloads enabled | Separate read/write ScaledObjects, replacing native HPAs |
| `monitoring.enabled` with workloads enabled | Read/write ServiceMonitors |
| `secrets.enabled` | Namespaced SecretStores and ExternalSecrets |
| `secrets.bootstrapSealed.enabled` | Namespace-bound encrypted bootstrap SealedSecrets |
| `backing.enabled` with queued workloads enabled | Kafka, KafkaNodePool, KafkaTopic, KafkaUser and Dragonfly instances |
| Controller dependency flags | Pinned operator Deployments and their supported upstream instances |

Keep dependency CRD-install flags false so every definition has one owner. Bootstrap
SealedSecret values contain encrypted token data separately for IIS and SQL namespaces.
The ciphertext is bound to its target name and namespace. Their retained resources
have an explicit owner-review boundary for deletion. Controllers must be ready before
custom resources reconcile. [Helm's CRD lifecycle](https://helm.sh/docs/chart_best_practices/custom_resource_definitions/)
separates first registration from later CRD upgrades and retirement.

Refresh the bundled definitions from the source lock:

```bash
poetry run python -m scripts.crds --write-chart --kubernetes-version 1.37.2
poetry run python -m scripts.crds --check-chart --kubernetes-version 1.37.2
```

Choose the exact frozen compatibility patch from `.cache/schemas/matrix.json` for a
refresh. CI checks the shipped projection against its own selected patch.

The native projection removes only schema description annotations. Named properties,
including a property named `description`, validation keywords, defaults, enums, CEL
rules, versions and API identities remain intact. `files/crd-provenance.json` binds
sources and hashes; `LICENSES/` retains upstream attribution. Original full schemas
remain in the independently compiled bundle. Namespace-dependent conversion webhooks
retain the separate bootstrap path and produce a diagnostic during native projection.

## Compile the locked inputs

From the repository root, install the locked Poetry environment, Helm and Go.
The exact native versions and Kubernetes source digests live in
[the native tool manifest](../.config/native-tools.json). Restore the committed
Helm dependency lock through the normal verification entrypoint:

```bash
poetry sync
poetry run python -m scripts.check helm
poetry run python -m scripts.crds --restore-dependencies \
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
The shared repository validator admits credential-free HTTPS indexes and the
reviewed public OCI registry `ghcr.io`. Helm registers HTTPS indexes alone; its
native OCI transport retrieves Dragonfly. The lock preserves each upstream archive
filename, digest and license identity, including Strimzi's original filename.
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
produces 53 definitions and 53 served GVKs. A complete compile checks fresh source
bytes even when a matching derived generation already exists. A changed existing
generation fails rather than replacing the conflicting files. Extra files and
symbolic links also fail admission; Helm receives exactly the compiled inventory.

## Release size and lifecycle

The expanded source inventory is measured by the complete Helm client-only release
serialization test, including dependency archives and their licenses. The native
chart projection preserves validation while removing schema descriptions. All
three tested release profiles remain below the 768,000-byte engineering budget.
The property gate repeats the measurement using Helm's official memory driver and
fake Kubernetes client. Kubernetes limits Secret data to
[1 MiB](https://kubernetes.io/docs/concepts/configuration/secret/#size-limit).

The original per-definition bootstrap charts retain full source annotations and
independent release sizing. Both installation paths use the same pinned source and
served-resource validation contracts. Cluster admission and the deployed release
Secret size receive rollout verification.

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
