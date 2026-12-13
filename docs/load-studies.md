# Load, scaling and traffic latency

A scaling result needs a known workload, observed capacity and a complete account of
successful and lost work. The bundled profiles exercise the read/write split, durable
SQL receipts, bounded admission, PID/static pools and the outer replica/node feedback
loops. Three provisioned Grafana dashboards connect those outcomes to platform cost
and measured communication boundaries.

<!-- toc:start -->
**Table of contents**

- [Plan a bounded study](#plan-a-bounded-study)
- [Separate capacity from adaptation](#separate-capacity-from-adaptation)
- [Install monitoring through its existing owner](#install-monitoring-through-its-existing-owner)
- [Run an admitted manual Job](#run-an-admitted-manual-job)
- [Read the traffic map](#read-the-traffic-map)
- [Refresh and validate](#refresh-and-validate)
<!-- toc:end -->

## Plan a bounded study

From the repository root, after `poetry sync`:

```bash
poetry run outsystems benchmark plan \
  --profile helm/outsystems/files/load/weak-read.json --capacity 4
```

Planning reads the selected file and prints its exact transformed stages. It opens
zero network listeners and sends zero requests. Profile definitions live in
[`helm/outsystems/files/load/`](../helm/outsystems/files/load/).

| Profile | Question and work |
| --- | --- |
| `smoke` | Forty mixed units test reads, positive stock corrections and durable receipts |
| `orders-smoke` | Twenty mixed units exercise ordinary inventory-consuming orders |
| `strong-read`, `strong-write` | Fixed 2,000 reads or 1,000 durable corrections across capacity points |
| `weak-read`, `weak-write` | 500 reads or 250 corrections per declared capacity unit |
| `strong-cached-read`, `weak-cached-read` | The corresponding cache-backed read comparison |
| `traffic-knee` | Five pressure/recovery steps from 100 to 2,000 scheduled units/s |
| `traffic-cycle` | Two complete five-phase low/peak/recovery cycles |
| `outer-autoscaling` | Three two-minute plateaus: 100, 500, then 100 units/s |
| `mixed-1000` | 60,000 units at 1,000 scheduled units/s, 80% reads |

A unit is one catalog read or a write followed through its durable receipt. Receipt
polling contributes additional HTTP attempts. The dashboards display logical units/s
and HTTP attempts/s separately. Correction profiles increment stock by one, preserving
write work as the inventory grows. `orders-smoke` consumes stock and exposes business
rejections. Run writes against an isolated, seeded fixture; restore it between matched
trials. Every write profile requires both `load.allowWrites: true` in Helm and the
corresponding runtime permission.

The executor supports `--client async` and `--client threads` with the same public SDK
operations and seeded traffic shape. Its own per-attempt retries are fixed at one for
capacity studies, making remote throttling observable. Durable receipt polling retains
its 30-second deadline. Open-loop arrivals shed explicitly at the configured active-work
ceiling; closed-loop profiles hold a fixed pool until every scheduled unit completes.
The complete transformed run is bounded at 100,000 units and 256 active operations.

The capacity knee is the region where extra offered traffic produces little extra
completed throughput while latency, rejection or shedding grows. Pressure profiles may
cross their acceptance bound deliberately. A nonzero Job exit retains the full report
and represents a failed acceptance point, alongside its measured overload evidence.

## Separate capacity from adaptation

For strong scaling, total work stays fixed. Let $T_p$ be complete measured wall time
at capacity $p$, including active-work drain. Speedup and efficiency are

$$
S_p = \frac{T_1}{T_p}, \qquad E_p^{\mathrm{strong}} = \frac{T_1}{pT_p}.
$$

For weak scaling, units, concurrency and offered rate grow by $p$. Its efficiency is

$$
E_p^{\mathrm{weak}} = \frac{T_1}{T_p}.
$$

Run matched points at 1, 2 and 4 units, with three repeated trials for each PID/static
and async/threaded combination. Share `studyId`, profile SHA, seed, capacity unit,
logical stack and target across a family; retain the same trial number across its
capacity points. A fresh run UUID keeps durable write identities distinct. The full
coordinates remain in every report and in the accepted-point table.

`values-scaling-read.yaml` freezes read replicas by setting `replicas == maxReplicas`.
Its single-core workers, eight-connection pod budget, one write replica and zero surge
fit the default database budget through four read replicas. Zero-surge rollout permits
one unavailable replica during replacement; complete rollout and readiness before
admitting measured traffic. For a static comparison, set both
`iis.runtime.admission.mode` and `load.controller` to `static`.

Freeze outer replica counts for strong/weak trials. Use `traffic-knee`, `traffic-cycle`
or `outer-autoscaling` with HPA/KEDA enabled for elastic studies, where observed replica
and node counts change over time. These elastic observations have separate interpretation
from fixed-capacity scaling efficiency. The SQL writer retains one primary: vary its
CPU or memory capacity with `capacityUnit: cpu-cores` or `memory-gib`, and use the
corresponding observed-capacity query. SQL readers require an actual configured readable
replica and replication/readiness evidence. A node-group study fixes machine shape and
changes ready node count through its existing autoscaler bounds.

The runner samples an explicit Prometheus capacity query every five seconds and at
phase boundaries. Empty, ambiguous, failed or nonfinite observations invalidate a
strong/weak point. Reported controller mismatches and known SQL-budget violations also
invalidate it. Accepted plots require both validity and the profile's loss/p95 limits;
raw failed points, shedding and missing timing/budget evidence stay visible.

## Install monitoring through its existing owner

Restore the committed dependencies with `helm dependency build helm/outsystems` before
rendering. Apply
[`values-observability.yaml`](../helm/outsystems/references/values-observability.yaml)
to the existing monitoring release. Its locked kube-prometheus-stack dependency supplies
Grafana, Prometheus, kube-state-metrics and Linux node-exporter. The profile enables
kubelet `/metrics/resource` for CPU/memory on both operating systems and preserves
node-pool, workload-class and service labels needed for joins. The optional
[`values-windows-io.yaml`](../helm/outsystems/references/values-windows-io.yaml)
adds the upstream Windows HostProcess exporter for disk and network counters. Its host
privileges require separate rollout review.

The dashboard ConfigMap uses `grafana_dashboard: "1"`, and its sidecar watches the
configured dashboard namespace. Existing monitoring installations can enable only
`monitoring.dashboards.enabled` and `monitoring.rules.enabled` while keeping
`kube-prometheus-stack.enabled: false`. Register the chart's PodMonitors, ServiceMonitors
and PrometheusRules with that installation's selectors. CRD bootstrap remains owned by
the existing definition releases; `--skip-crds` preserves their ownership.

| Dashboard UID | Evidence |
| --- | --- |
| `outsystems-scaling` | Strong/weak elapsed time and efficiency, accepted coordinates, raw failures, p95, remote errors and generator shedding |
| `outsystems-node-groups` | Every declared pool, ready capacity, requested/used CPU, memory, service replica counts, disk/network activity and pipeline units per used core/GiB |
| `outsystems-traffic` | Directed service map with boundary p95, latency over time, failures and instrumentation coverage |

Node-group and service inventories come from Terraform's pool declarations and
[`.config/observability.json`](../.config/observability.json). Planned capacity has its
own coverage tables. The chart owns IIS, the SQL primary and optional queued read,
write-admission and collector Deployments with private metric Services. Read replicas
remain externally configured SQL targets. Kafka and Dragonfly use the backing-service
contract described in the [delivery guide](delivery.md). The queued-service metrics
become visible after deployment and scraping; measured GKE scaling and recovery
results follow the separate remote acceptance run. Controller and monitoring capacity views show their cost
alongside business load. This separates direct service scaling experiments from the
resource cost of the platform supporting them.

Choose cluster, namespace, node group and workload class through wildcard-capable
selectors. Use a stable cluster label in a federated datasource or collector relabeling;
a single-cluster local Prometheus can operate with that label absent. Keep the same
logical `OUTSYSTEMS_STACK` on application metrics and `monitoring.stack` on load Jobs.
The units-per-core/GiB panels divide whole-pipeline throughput by each group's observed
resource use. They express pipeline resource cost, while dedicated strong/weak trials
measure the selected service's capacity.

## Run an admitted manual Job

The chart leaves `load.enabled: false` by default. Load never starts from an ordinary
upgrade unless explicitly enabled. Apply the scaling profile to the existing workload
release, preserving its protected values and immutable workload image. Defaults name
that release `application` in `platform-system`; overrides retain their own names.
The following command renders the proposed study locally:

```bash
helm template application helm/outsystems --namespace platform-system \
  --values helm/outsystems/references/values-property-tests.yaml \
  --values helm/outsystems/references/values-scaling-read.yaml \
  --set load.image=example.invalid/load@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  --set load.configurationSecret=load-inputs
```

The reserved image and Secret name above are synthetic render inputs. For an approved
live study, supply the published load-image digest and an existing namespaced Secret
through the deployment's protected values. ESO or Sealed Secrets can deliver that Secret
into `network.generatorNamespace`. It contains:

| Key | Responsibility |
| --- | --- |
| `OUTSYSTEMS_BASE_URL` | Existing Gateway or application endpoint |
| `OUTSYSTEMS_READ_URL`, `OUTSYSTEMS_WRITE_URL` | Optional split endpoints; the SDK preserves base fallback precedence |
| `OUTSYSTEMS_PROMETHEUS_URL` | Private Prometheus origin used for query-only evidence |
| `OUTSYSTEMS_CAPACITY_QUERY` | Exactly one finite positive capacity sample for the selected service/unit |

For a replica trial, select available replicas of the target Deployment. Include a
freshness condition in the query so stale samples yield missing evidence, for example
using `time() - timestamp(...) < 30` on that same observation. CPU trials instead select
ready capacity or container CPU limits, matching the declared unit. The runner validates
the returned coordinate; engineers own the service-specific query semantics.

The Job owns a non-root, read-only-root container, bounded resources, a 90-second drain
budget, scrape priming, a total deadline and a retained report PVC. It verifies its own
Prometheus scrape before traffic when pod identity and query configuration are present.
The PodMonitor interval must fit the initial 30-second priming and final 45-second hold.
A permanent create-only report claim rejects duplicate coordinates, including retries
after failure. Select a fresh `studyId` or trial for another execution. The Job name hashes
all load settings; repeated ordinary upgrades preserve the same immutable Job identity.
Clean finished Jobs through the TTL and retain reports through the PVC's independent
lifecycle. Start one study at a time so load and baseline measurements stay attributable.

For a local process against an already approved test endpoint, after setting those same
protected environment inputs:

```bash
poetry run outsystems benchmark run \
  --profile helm/outsystems/files/load/smoke.json \
  --controller static --target iis --client async \
  --study-id smoke-check --trial 1 --report /tmp/outsystems-smoke-check.json
```

Write profiles additionally require `OUTSYSTEMS_LOAD_ALLOW_WRITES=true`. SIGTERM/SIGINT
stops admission, drains bounded transport work, closes listeners and joins owned threads.
Partial/cancelled studies exit unsuccessfully; their ownership claim stays reserved.
Use `outsystems --debug` for bounded diagnostics. Endpoints, request payloads and
credentials stay outside reports, metric labels and logs.

## Read the traffic map

The map uses [Grafana's native node-graph frames](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/node-graph/)
with Prometheus histograms. It needs the existing metrics stack; Loki is optional.
The IIS handler emits admitted application time and measured SQL-driver waits through
`Server-Timing`. The load client records actual HTTP durations after bounded response
processing. A Gateway path supplies load-to-Gateway HTTP time and reported application
time on the Gateway-to-service relation. A direct IIS/API path supplies the direct
client edge. SQL measurements include driver/network waiting and SQL execution.

The Python API measures SQL, cache and Kafka boundaries, and its collector measures
SQL application and successful-message poll waits. A poll wait measures the client's
wait for that returned record; broker queue residence has a separate measurement
contract. The service map is an aggregate of observed boundaries. Nested application
and SQL durations overlap, so adding their p95 values would double-count work. For a
boundary observed both locally and through forwarded headers, the query selects owned
server evidence first. Missing instrumentation stays explicit in coverage panels.

Dependency edge diagnostics can also use the runtime's existing DEBUG structured logs.
An existing Loki/Alloy installation may ingest those bounded role/duration records for
log drill-down. This change adds zero log-store deployments or retention policies.

## Refresh and validate

Dashboards are generated through the official Grafana Foundation SDK; query grammar
and independent scaling examples use the pinned official Prometheus validator.
Source generators live under `scripts/observability/`. Regenerate through the maintained
entrypoint instead of editing dashboard JSON:

```bash
poetry run python -m scripts.observability --write --native
poetry run python -m pytest tests/benchmark tests/helm/test_observability.py -q
pwsh -NoLogo -NoProfile -File scripts/ci/Test-PowerShell.ps1
poetry run python -m scripts.check helm
```

Local HTTP fixtures exercise the real client, Flask routes, timing headers, reports and
thread/async execution with explicit in-memory SQL/broker doubles. Native Windows CI
owns ASP.NET/SQL integration. Chart tests validate exact rendered custom-resource schemas
and complete release size. Live GKE efficiency, replica/node reaction and the 1,000-unit/s
acceptance target require measured runs after an approved deployment.
