# Delivery acceptance

<!-- toc:start -->
**Table of contents**

- [Admission sequence](#admission-sequence)
- [Publication hold](#publication-hold)
- [Pending implementation and live evidence](#pending-implementation-and-live-evidence)
- [Kubernetes compatibility](#kubernetes-compatibility)
- [Windows runner readiness](#windows-runner-readiness)
- [Source acceptance and coverage](#source-acceptance-and-coverage)
- [Remote rollout preparation](#remote-rollout-preparation)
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
verified image attestations, and protected plan/apply entrypoints. Kafka and
Dragonfly backing services require their reviewed installation, credentials and
network admission before queued traffic begins. These items gate the paid rollout.

The optional readable SQL replica also requires a configured replication topology,
its own persistent storage and lag/readiness verification. Merely adding a reader
node supplies compute capacity; it leaves SQL replication as a separate operation.
Windows SQL remains an explicitly licensed alternative profile.

Native Windows CI runs compilation and two IIS smoke profiles. The twenty browser/IIS/SQL acceptance cases
are held at the container-to-host TCP probe in the [owned SQL Express fixture](../tests/e2e/iis/README.md). Mixed-OS SQL
networking and the deployed Gateway require the cluster test environment. Registry federation and repository permissions require
the deployed Cloud foundation. Local source and mock tests establish their checked
contracts, while these live acceptance steps establish runtime behavior.

## Kubernetes compatibility

The [schema-source policy](../.config/schemas/README.md) selects the latest patch
in each of the latest three published GKE minor versions for its configured
release channel. CI freezes one public metadata observation and upstream schema
revision before its chart matrix starts. Third-party schemas stay cache-only;
the source repository retains policy and retrieval code.

Each coordinate runs strict chart properties, all 42 CRD definitions and the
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
Windows LTSC 2022 nodes run IIS. Ubuntu nodes run SQL, the queued services and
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
