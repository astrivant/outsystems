# Delivery acceptance

<!-- toc:start -->
**Table of contents**

- [Admission sequence](#admission-sequence)
- [Publication hold](#publication-hold)
- [Licensed O11 artifact handoff](#licensed-o11-artifact-handoff)
- [Pending implementation and live evidence](#pending-implementation-and-live-evidence)
- [Kubernetes compatibility](#kubernetes-compatibility)
- [Windows runner readiness](#windows-runner-readiness)
- [Source acceptance and coverage](#source-acceptance-and-coverage)
- [Remote rollout preparation](#remote-rollout-preparation)
- [Optional queued backing services](#optional-queued-backing-services)
- [Protected plan review and apply](#protected-plan-review-and-apply)
- [Existing signer enrollment](#existing-signer-enrollment)
<!-- toc:end -->

The maintained branch adds the workload-owned GKE module, independent role pools,
scoped Cloud delivery contract, IIS read/write surrogate and modular Helm chart.
The existing Pages deployment retains its simulated inventory.

## Admission sequence

1. Validate and review the Cloud foundation and workload source.
2. Review the paid foundation plan, outsystems node floors and upper bounds.
3. Deploy the approved Cloud foundation, then reconcile the consumer environment.
4. Verify project-scoped signing keys and registry push/pull permission boundaries.
5. Publish immutable, signed native images from the accepted version tag.
6. Apply the reviewed workload cluster and platform plans.
7. Complete SQL, DNS, networking, scaling and load acceptance, then change the endpoint.

## Publication hold

`release.yml` verifies tag signatures and runs the frontend and infrastructure
gates. Its explicit `signing-admission` job currently holds registry publication
before federation or uploads. Complete managed signing-generation enrollment,
artifact signatures and independent verification before removing that hold.
The protected foundation configuration alone grants the registry route; it carries
zero signing keys.

## Licensed O11 artifact handoff

**Existing pipeline:** Relay Supply builds its own Windows/IIS image. No O11
artifact enters that workflow or the existing Helm IIS deployments.

**Windows VM path:** The opt-in [Terraform root](../terraform/projects/outsystems/o11)
declares four private Windows hosts (LifeTime, one deployment controller and two
IIS front ends in different zones) and an immutable-tag Docker Artifact Registry.
It consumes existing project, subnet and state-bucket inputs without changing
Cloud. It does not install O11, add a load balancer, install SQL, open firewalls or
grant IAM. Use a separately approved SQL HA endpoint, management path, O11
license/installation, backups and edge rollout. LifeTime and the target Deployment
Controller publish to the registered IIS hosts; no image or pod rollout is involved.

**Optional GKE path:** Confirm vendor support for the exact O11 version, license,
Windows image and GKE topology before starting. O11 must generate the approved
container bundle. The builder expects a ZIP with the vendor Dockerfile at the
root; confirm the actual export layout with a licensed fixture before enabling CI.
Keep the ZIP and any proprietary content out of the public repository and public
CI. Record the O11 app and release version, source environment, bundle digest,
review approval and final image digest in a private release record. Use a reviewed
bundle on an isolated, least-privilege Windows build runner. Do not pass secrets
as Docker build arguments or embed them in the bundle.

```powershell
python scripts/o11/build-image.py --bundle app.zip --sha256 APPROVED_SHA256 --image o11-catalog:v123
```

The builder only builds locally. Validate the image on LTSC 2022 with an
approved application health path and a real staging database. Sign and
independently verify the exact registry digest under the existing publication
policy before admitting it to Helm. Registry publish and GKE pull permissions
must be approved separately and scoped to this repository; the Relay signing
hold is unchanged. Apply only from a separately approved deployment workflow:

```sh
helm upgrade --install catalog helm/o11-app --namespace o11-staging \
  --set enabled=true --set-string image=REGISTRY/IMAGE@sha256:APPROVED_DIGEST \
  --set-string readinessPath=/APP_HEALTH --wait --timeout 10m
```

The chart creates a distinct Deployment and ClusterIP Service on an existing
Windows IIS pool. It never changes Relay's pods, Service or Gateway. Compare
previous and new releases against database/schema compatibility before rollback;
an image rollback does not reverse schema changes. No live licensed build,
registry publication, traffic cutover, or GKE acceptance is claimed.

## Pending implementation and live evidence

The platform root now models ordered CRD, controller and workload releases.
The [versioned CRD/schema compiler](crd-bootstrap.md) now supplies source-bound
bootstrap charts and native validation. The bounded HTTPS load generator,
capacity recording, Prometheus rules and Grafana dashboards are implemented in
[`pkg/outsystems/benchmark`](../pkg/outsystems/benchmark) and
[`helm/outsystems/files`](../helm/outsystems/files). Optional queued read,
write-admission and collector delivery lives under
[`templates/queued`](../helm/outsystems/templates/queued).

Remaining delivery work includes signing-key lifecycle enrollment, independently
verified image attestations and complete signed-release assembly/acceptance.
Protected plan/apply source entrypoints now live in `lab-deploy.yml` and
`scripts/deployment.py`. Kafka and Dragonfly backing services have optional
operator-managed chart profiles, with exact CRD/schema provenance. Their reviewed
installation, credentials and network admission precede queued traffic. These
activation steps gate the paid rollout.

The optional readable SQL replica also requires a configured replication topology,
its own persistent storage and lag/readiness verification. Merely adding a reader
node supplies compute capacity; it leaves SQL replication as a separate operation.
Windows SQL remains an explicitly licensed alternative profile.

Native Windows CI owns compilation, two IIS smoke profiles, direct SDK receipt
acceptance and twenty serialized browser/IIS/SQL cases through the
[owned SQL Express fixture](../tests/e2e/iis/README.md). Mixed-OS SQL
networking and the deployed Gateway require the cluster test environment. Registry federation and repository permissions require
the deployed Cloud foundation. Local source and mock tests establish their checked
contracts, while these live acceptance steps establish runtime behavior.

## Kubernetes compatibility

The [schema-source policy](../.config/schemas/README.md) selects the latest patch
in each of the latest three published GKE minor versions for its configured
release channel. CI freezes one public metadata observation and upstream schema
revision before its chart matrix starts. Third-party schemas stay cache-only;
the source repository retains policy and retrieval code.

Each coordinate runs strict chart properties, all 53 CRD definitions and the
negative resource-schema cases. Native cluster admission, regional rollout and
mixed-OS behavior remain live deployment acceptance steps.

## Windows runner readiness

Service image definitions live under `services/iis/Dockerfile` and
`services/nginx/Dockerfile`; both builds use the repository root context.
Native smoke probes live under `tests/services/`, and browser configuration lives
under `tests/e2e/`. The [test index](../tests/README.md) documents their commands.

Both native IIS verification and private image publication call
`scripts/ci/Start-WindowsDocker.ps1` before building. The script starts the existing
Docker service when stopped, waits for Running, then probes the Windows Docker
API with bounded backoff. The step has its own two-minute limit. Missing services,
a different container OS and exhausted probes fail the job before publication.

This follows the [runner-image maintainers' remedy for the Windows boot race](https://github.com/actions/runner-images/issues/13729).
The failed [Windows job](https://github.com/astrivant/outsystems/actions/runs/49027296124)
reported a missing Docker named pipe before the image build began.

## Source acceptance and coverage

The source gate checks `.github/review-evidence/work.json`, `work.md` and
`work.mmd` against their reviewed `work.sha256.json` receipt through
`python -m scripts.work_graph`. After reviewing changed graph inputs and exports,
refresh that receipt explicitly with `python -m scripts.work_graph --write`.
This binds the reviewed bytes; graph review owns their meaning.

The source gate measures executable lines in `pkg/outsystems` and the standalone
client through the source contract suite. Raw JSON/XML and a source-bound badge
receipt are retained as the `python-runtime-coverage` CI artifact for seven days.
Main's existing Pages job publishes the same run's badge and receipt after all
required checks succeed. The README badge becomes available after that first
accepted main deployment. This measurement covers Python source contracts;
native SQL, Windows/IIS, frontend browser and GKE acceptance have separate evidence.

The local equivalent, from the repository root after `poetry sync` and `npm ci`:

```bash
poetry run python -m scripts.check source --coverage
poetry run python -m scripts.coverage --source "$(git rev-parse HEAD)"
```

The second command binds the local report to the selected commit. Keep local
working-tree overlays explicit when interpreting that report. Actionlint,
Markdown MathJax/KaTeX and Mermaid parsing run in the same source gate and hooks.
The JavaScript grammar checker covers maintained `.mjs` files; Vite and browser
acceptance compile and execute the React JSX frontend.

The independent `security` CI coordinate audits every published Python package
in the universal Poetry lock and the locked npm tree. All platform coordinates
remain in scope. The declared first-party client path is excluded from registry
vulnerability queries; unexpected package origins fail projection. The audit
consumes exact requirements without dependency resolution or installation. Run it locally with
`poetry run python -m scripts.check security`; the Python report is written to
`.cache/validation/python-audit.json`.


## Remote rollout preparation

The remote rollout uses the regional GKE roots in
`terraform/projects/outsystems/cluster` and `terraform/projects/outsystems/platform`.
Windows LTSC 2022 nodes run IIS. Terraform explicitly selects
`OS_VERSION_LTSC2022`, and Windows pods require the matching 2022 node label.
[The GKE image contract](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/creating-a-cluster-windows)
otherwise defaults earlier supported minors to LTSC2019. Ubuntu nodes run SQL, the queued services and
controllers. The Mac remains a source-validation workstation.

The foundation publishing route must name `.github/workflows/release.yml` and
its `registry-publish` environment. Both the release workflow and the foundation
configurator use the encrypted `GKE_LAB_CONFIGURATION` secret. From the existing
foundation checkout, preview configuration delivery with:

```bash
poetry run cloud projects configure-lab --project outsystems --reviewer "$GITHUB_ACTOR"
```

`GITHUB_ACTOR` identifies the eligible review contact. The preview checks the
already-deployed foundation. Add `--apply` only when that foundation and its
cost window have been approved; it configures the consumer environment and secret.

The next deployment review needs the enabled cluster's exact Terraform plan,
node floors and ceilings, Windows licensing, disk and backup storage, load
balancer and NAT charges. Registry publication also requires the managed signing
lifecycle. The existing publication hold keeps those prerequisites visible.

## Optional queued backing services

[`values-backing.yaml`](../helm/outsystems/references/values-backing.yaml) renders a
three-member persistent Kafka quorum and a two-pod Dragonfly primary/replica pair.
Install the pinned Strimzi 1.3.1 and Dragonfly operator v1.9.0 controllers first,
using `controllers.kafka` and `controllers.cache` in the platform root. Both
controllers use two replicas with leader election. The application phase consumes
their native CRDs and keeps child CRD installers disabled.

Kafka quorum pods require distinct on-demand hosts and spread across selected
zones. Regional pools expose all configured zones, start at zero and let their
total autoscaler bounds select capacity. On-demand pools use `BALANCED`; Spot pools
use `ANY`. This follows [GKE's location-policy contract](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler#location_policy).
The immutable Kafka/cache image references, cache credential Secret and Kubernetes
API egress CIDR are explicit rollout inputs. The reference profile uses reserved
synthetic values for rendering.

Kafka TLS client keys are generated by the Strimzi User Operator and referenced
in the same application namespace. API and collector users have separate exact
topic/group ACLs. Pod environment references carry the three PEM fields already
supported by the Python runtime. Cache authentication uses an existing same-namespace
Secret. Network policies admit queued clients, replication and the selected cache
operator, with DNS and Kubernetes API destinations explicitly scoped.

Use [Strimzi's supported releases](https://strimzi.io/downloads/) and the
[Dragonfly operator contract](https://www.dragonflydb.io/docs/getting-started/kubernetes-operator)
for controller upgrade planning. Both operator sources carry Apache-2.0 licenses;
Dragonfly server distribution follows its separate upstream license. Cache
replication is asynchronous and serves disposable read data. Kafka retains durable
orders; SQL remains the canonical inventory and order store. Cluster failover,
quorum disruption and cache rebuild are live acceptance scenarios.

## Protected plan review and apply

The manual `lab-deploy.yml` workflow selects `plan` or `apply`, `cluster` or
`platform`, and the corresponding phase. It verifies the signed semver tag, runs
source acceptance and enters the reviewer-protected `lab-deploy` environment.
A named local action mints the separate deployer identity. Publishing credentials
remain scoped to the registry route.

Cloud's existing configurator supplies `GKE_LAB_CONFIGURATION`. The additional
protected `OUTSYSTEMS_DEPLOYMENT_VARIABLES` Secret contains two JSON objects,
`cluster` and `platform`, holding reviewed zones, versions, node bounds, cluster
name, immutable images and runtime Secret references. Foundation project/network,
state ownership and recovery identities come from the delivered configuration;
workload variables leave those fields to their owner.

After the foundation and cost window are approved, dispatch a plan from this
checkout. `RELEASE_TAG` selects the reviewed signed tag:

```bash
gh workflow run lab-deploy.yml --repo astrivant/outsystems --ref "$RELEASE_TAG" \
  -f action=plan -f target=cluster -f phase=cluster
```

The receipt exposes only source and plan SHA-256. Binary plans stay in the private
state bucket under the source/target/phase/digest coordinate, using create-only
writes and generation-pinned reads. Temporary variable files, backend metadata and
native diagnostics stay in an owner-only runtime directory and are removed when
the command exits. Public workflow logs and artifacts contain zero plan contents.
Storage uses the bucket's provider encryption. Credentials, provider memory and
runner runtime files retain their ordinary execution lifetime.

An authorized operator can fetch and inspect the exact plan locally using the same
protected environment inputs and current Google authentication:

```bash
DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA=true \
poetry run python -m scripts.deployment fetch --target cluster --phase cluster \
  --source "$SOURCE_COMMIT" --plan-sha256 "$PLAN_SHA256" --output reviewed.tfplan
terraform show reviewed.tfplan
```

Retain this file privately while reviewing resource changes, licensing, node/disk
floors and ceilings, networking charges and deletion behavior. Then explicitly
submit the independently reviewed digest:

```bash
gh workflow run lab-deploy.yml --repo astrivant/outsystems --ref "$RELEASE_TAG" \
  -f action=apply -f target=cluster -f phase=cluster -f plan-sha256="$PLAN_SHA256"
```

Platform phases proceed as `crds`, `controllers`, then `workloads`, each with its
own reviewed plan. The controller release owns the configured IIS and SQL
namespaces before namespace-scoped operator Roles are installed. Namespace objects
carry Helm retention annotations; deleting a release preserves their resources and
data. `namespaces.create=false` reuses an existing external namespace owner.
`namespaces.includeGenerator=true` admits the selected load namespace before
manual load Jobs; an enabled load profile also requests that namespace through the
same controller owner. The application release always leaves namespace creation
with the controller release. Optional observability releases reuse this owner. Apply consumes the saved binary plan; Terraform rejects changed
state. CRD/controller release ordering is explicit; broker/cache resource readiness
and native admission receive bounded rollout checks before traffic is admitted.
Cloud owns the two keyless recovery identities. Its narrow resource-level policy
delegation lets this state attach namespace-specific Workload Identity while
keeping project IAM administration with the foundation.

## Existing signer enrollment

The maintained helper verifies an existing protected signer and its independently
trusted SPKI SHA-256, checks the selected GitHub environment's human reviewer and
sole `v*` tag rule, and refuses a different existing signing identity. It creates
zero keys. Source capability and credential delivery have separate boundaries.

Prerequisites: `gh`, Cosign, a configured protected environment, and the
existing key's retained recovery record in the approved secret manager. Supply
`COSIGN_PRIVATE_KEY`, `COSIGN_PASSWORD` and `COSIGN_PUBLIC_KEY_SHA256` through that
manager. `RELEASE_SIGNING_ENV_FILE` names a local reference-only 1Password environment
file, outside Git. From this checkout:

```bash
op run --env-file "$RELEASE_SIGNING_ENV_FILE" -- \
  poetry run python -m scripts.release.enroll --repo astrivant/outsystems
```

The command verifies only. After explicit credential-delivery approval, add
`--apply` to project the same signer to the selected environment. `--key-dir`
accepts an existing owner-only temporary parent directory for local execution.
Child key files are mode 0600 and are removed on exit. The original recovery record
remains the durable source. The trusted pin is delivered before either secret so
an interrupted delivery can resume with that same signer.

`COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD` persist encrypted in GitHub when delivered;
reviewed release workflow code can consume them. Enrollment leaves registry
publication held. Durable managed-generation admission, finalized artifact signing,
draft-release assembly and independently downloaded output verification require
the subsequent reviewed release implementation and explicit activation. A valid
signer preflight establishes its checked key relationship and destination policy.
