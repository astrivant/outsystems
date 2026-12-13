# IIS read/write service

<!-- toc:start -->
**Table of contents**

- [IIS read/write service](#iis-readwrite-service)
  - [Build and verify on Windows](#build-and-verify-on-windows)
  - [Runtime inputs](#runtime-inputs)
  - [PowerShell development](#powershell-development)
  - [CPU, memory and worker processes](#cpu-memory-and-worker-processes)
  - [Client and inventory API](#client-and-inventory-api)
  - [Adaptive request pool](#adaptive-request-pool)
<!-- toc:end -->

The Windows image serves the existing storefront and a bounded ASP.NET Framework
surrogate API. `OUTSYSTEMS_ROLE` selects read or write handling. `IIS_IP_ADDRESS` and
`IIS_PORT` configure the listener through
[`IisListenerConfiguration`](powershell/OutSystems.IisConfiguration/OutSystems.IisConfiguration.psm1) at startup; the Helm equivalents are
`iis.bindAddress` and `iis.port`.

The read tier returns the synthetic catalog. The write tier accepts an item and
UUID retry identity, then applies the stock change and order insertion in one SQL
transaction. A repeated identity returns its committed stock receipt;
a different item with the same identity receives a conflict. The pod's SQL budget is divided across its worker processes. Admission waits and
request bodies also have explicit limits. Sequential IIS recycling preserves the
configured worker ceiling.

[`Initialize.ps1`](Initialize.ps1) is a thin main entrypoint for a separate, bounded Job.
[`SqlBootstrapConfiguration`](powershell/OutSystems.SqlConfiguration/OutSystems.SqlConfiguration.psm1) reads the selected
process inputs once, validates required values and supplies parameter-bound credentials.
[`SqlBootstrap`](powershell/OutSystems.SqlBootstrap/OutSystems.SqlBootstrap.psm1) owns connection, command and pool cleanup.
`SQL_BOOTSTRAP_AUTHENTICATION` selects `Password` by default; the native Windows
fixture selects `Integrated` and keeps `sa` disabled.

The bootstrap runner creates the synthetic database,
read/write logins and tables through parameter-bound SQL. Existing stock and order
history survive repeated initialization. Runtime pods receive only their selected
role password. SQL sessions use encryption and the development SQL certificate trust setting.

`/healthz` exposes process liveness. `/startupz` waits for the entrypoint-resolved
worker and SQL budgets to reach the worker environment, and `/readyz` then checks
the SQL path. Business work remains at 503 during this configuration phase.
`/status` exposes the configuration flag and process snapshot; `/metrics` reports local requests. The public Gateway exposes the storefront and business API paths.
The Windows job also runs the [real SQL browser suite](../../tests/e2e/iis/README.md). Cross-OS SQL integration
and shutdown under active SQL work are cluster acceptance checks.

## Build and verify on Windows

Prerequisites: the locked Node environment and a Windows Docker daemon supporting
LTSC 2022 process isolation. Run from the repository root in PowerShell:

```powershell
npm ci
npm run build
docker build --isolation=process --file services/iis/Dockerfile --tag relay-demo:iis .
./tests/services/iis/Test-Service.ps1 -Image relay-demo:iis
./tests/services/iis/Test-Service.ps1 -Image relay-demo:iis -WorkerProcesses 2 -Automatic
```

The test transfers `tests/services/iis/Invoke-Probe.ps1` into a disposable
container, checks the storefront and handler liveness, then removes the container.
Use `-Verbose` for step diagnostics, `-Port 8081` to verify another IIS listener,
and `-Address` to select the probe interface inside the container.
GitHub's native Windows job executes this same test. macOS development uses the
browser tests and the [Linux storefront](../nginx/README.md).

## Runtime inputs

| Environment input | Responsibility | Requiredness and default |
| --- | --- | --- |
| `OUTSYSTEMS_ROLE` | Select read or write handlers | Defaults to `read`; Helm supplies each tier explicitly |
| `IIS_IP_ADDRESS` | Select the container interface | Defaults to `*` |
| `IIS_PORT` | Select the container listener | Defaults to 80 |
| `SQL_SERVER` | Select the role's SQL endpoint | Required for SQL-path readiness and business work |
| `SQL_PASSWORD` | Authenticate the selected role | Required for SQL work; delivered through the chart's Secret reference |
| `IIS_WORKER_PROCESSES` | Select the worker ceiling | Standalone default `1`; chart default `auto` |
| `IIS_MAX_WORKER_PROCESSES` | Bound automatic process selection | Defaults to 64; CPU, memory and SQL budgets further restrict selection |
| `IIS_CPU_LIMIT_MILLICORES` | Supply the container CPU limit | Chart reads `limits.cpu`; standalone uses the CLR processor observation |
| `IIS_MEMORY_LIMIT_BYTES` | Supply the container memory limit | Chart reads `limits.memory`; optional standalone input |
| `IIS_MEMORY_RESERVE_PERCENT` | Reserve memory outside worker private-memory watermarks | Defaults to 25 |
| `IIS_MIN_WORKER_MEMORY_MIB` | Bound process count by a minimum memory allocation | Defaults to 256 MiB |
| `SQL_POD_CONNECTION_LIMIT` | Share SQL connections across all worker processes | Chart default 8; required for multiple workers |
| `SQL_MAX_POOL_SIZE` | Supply the standalone single-worker SQL ceiling | Defaults to 8; `Start.ps1` derives it from the pod budget when supplied |

The chart's bootstrap Job runs `Initialize.ps1` separately from serving. Its
administrator credentials remain confined to that job; ordinary pods receive the
selected application-role password. See the [Helm configuration](../../helm/outsystems/README.md)
for credential references, placement and rollout connection budgets.

## PowerShell development

Executable scripts use named main functions. The image installs the named `OutSystems.*`
modules under the standard Windows PowerShell module directory. Startup resolves
classes through `PSModulePath`, independently of the container working directory.
The [PowerShell module contract](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_using)
defines name-based discovery and class imports. Configuration and SQL execution live
in typed classes, while `powershell/OutSystems.Environment/OutSystems.Environment.psm1` owns selected environment
reads. The scripts retain their existing CLI parameters and standard `-Verbose`
and `-Debug` controls.

From the repository root with PowerShell 7.4+ installed:

```powershell
pwsh -NoLogo -NoProfile -File scripts/ci/Test-PowerShell.ps1
```

This restores pinned PSScriptAnalyzer and Pester packages into the ignored cache,
checks Windows PowerShell 5.1 syntax, validates entrypoint structure, and runs the
listener/bootstrap/worker configuration tests in a fresh process launched from a temporary directory. This keeps the pinned
Pester assembly separate from preloaded runner and analyzer modules. `scripts/powershell/EntryPoints.ps1`
checks the finite script inventory; `-Write` wraps reviewed flat scripts using
PowerShell's parser and preserves parameter forwarding.

## CPU, memory and worker processes

A single IIS worker uses the .NET thread pool across the processors available to
its container. The chart also supports a bounded web garden: `iis.runtime.workerProcesses`
selects `auto` or a fixed count such as `"2"`, with `maxWorkerProcesses` as its ceiling.
[Microsoft documents this web-garden setting](https://learn.microsoft.com/en-us/iis/configuration/system.applicationhost/applicationpools/add/processmodel/)
as the maximum active worker count.
The default automatic profile allows up to two workers under the two-CPU limit.
WAS starts additional workers as demand requires and owns their lifecycle; `Start.ps1` configures their lifecycle through IIS.

Kubernetes supplies CPU millicores and memory bytes through resource-field references.
Automatic selection takes the smallest of the process ceiling, CPU ceiling, CLR
processor count, available SQL slots and configured worker-memory allocations.
Each worker receives `floor(iis.connectionPool / workers)` SQL connections, so
adding processes preserves the same total pod connection budget. The chart's
rollout and HPA checks continue to use that pod-wide budget.

For the default two-CPU, 2 GiB profile, two workers receive four SQL connections
each and a 768 MiB private-memory recycling watermark. [IIS uses this watermark to trigger recycling](https://learn.microsoft.com/en-us/iis/configuration/system.applicationhost/applicationpools/add/recycling/periodicrestart/).
A 25 percent memory reserve
provides planning headroom for other container processes and overhead. `minimumWorkerMemoryMiB` supplies
a configurable allocation floor when selecting the process count. IIS owns the
recycling watermarks; Kubernetes enforces the hard container limit. Worker budgets
are selected at startup and take resource changes through a rollout.

`/status` exposes the responding worker PID, process/thread counts, CPU time,
working set, private memory and resolved SQL budgets. Handler counters include
a `process_id` label; a scrape observes the responding worker. Kubernetes supplies
the aggregate container CPU and memory measurements. These operational paths stay
outside the public Gateway allowlist.

The Windows job exercises one and two worker processes under the same two-CPU,
2 GiB Docker limits from an unrelated working directory, including automatic selection, then probes actual `w3wp` child counts and application settings.
Pester covers fractional CPU, memory floors, SQL-slot bounds and caller-selected
fixed counts. The process checks establish configuration and runtime cardinality;
throughput comparisons require the separate load test.

References: [IIS process model](https://learn.microsoft.com/en-us/iis/configuration/system.applicationhost/applicationpools/add/processmodel),
[IIS CPU affinity](https://learn.microsoft.com/en-us/iis/configuration/system.applicationhost/applicationpools/add/cpu),
and [Kubernetes resource-field inputs](https://kubernetes.io/docs/concepts/workloads/pods/downward-api/).

The native smoke step has a seven-minute deadline and logs each container/probe/cleanup phase.

## Client and inventory API

The [standalone Python client](../../pkg/outsystems-client/README.md) supports this
service's direct SQL responses and the queued Python API. Catalog and receipt reads
run on the read tier. Orders and inventory corrections run on the write tier.
The [API contract](../../docs/api.md) defines payloads, stable identities and status
codes. Both services use the canonical SQL queries packaged from `pkg/outsystems/sql`.

## Adaptive request pool

Each worker's SQL share bounds an owned asynchronous admission pool. PID adjusts its
active slots using measured service latency, demand, completion rate and process
resource shares. The [controller guide](../../docs/adaptive-concurrency.md) describes
the feedback law, safeguards, static baseline, environment inputs and metrics.
