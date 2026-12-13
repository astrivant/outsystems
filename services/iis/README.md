# IIS read/write service

<!-- toc:start -->
**Table of contents**

- [IIS read/write service](#iis-readwrite-service)
  - [Build and verify on Windows](#build-and-verify-on-windows)
  - [Runtime inputs](#runtime-inputs)
<!-- toc:end -->

The Windows image serves the existing storefront and a bounded ASP.NET Framework
surrogate API. `LAB_ROLE` selects read or write handling. `IIS_IP_ADDRESS` and
`IIS_PORT` configure the listener at startup; the Helm equivalents are
`iis.bindAddress` and `iis.port`.

The read tier returns the synthetic catalog. The write tier accepts an item and
UUID retry identity, then applies the stock change and order insertion in one SQL
transaction. A repeated identity returns its original order's current stock;
a different item with the same identity receives a conflict. Per-process SQL
pools, admission waits and request bodies have explicit limits. Sequential IIS
recycle and one worker process keep per-pod connection accounting consistent.

`Initialize.ps1` runs as a separate, bounded Job. It creates the synthetic database,
read/write logins and tables through parameter-bound SQL. Existing stock and order
history survive repeated initialization. Runtime pods receive only their selected
role password. SQL sessions use encryption and the lab's self-signed-certificate
trust setting.

`/healthz`, `/readyz` and `/metrics` expose process, SQL-path and local request
status. The public Gateway exposes the storefront and business API paths.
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
| `LAB_ROLE` | Select read or write handlers | Defaults to `read`; Helm supplies each tier explicitly |
| `IIS_IP_ADDRESS` | Select the container interface | Defaults to `*` |
| `IIS_PORT` | Select the container listener | Defaults to 80 |
| `SQL_SERVER` | Select the role's SQL endpoint | Required for SQL-path readiness and business work |
| `SQL_PASSWORD` | Authenticate the selected role | Required for SQL work; delivered through the chart's Secret reference |
| `SQL_MAX_POOL_SIZE` | Bound per-process SQL concurrency | Defaults to 8; accepted range 1 through 64 |

The chart's bootstrap Job runs `Initialize.ps1` separately from serving. Its
administrator credentials remain confined to that job; ordinary pods receive the
selected application-role password. See the [Helm configuration](../../helm/outsystems/README.md)
for credential references, placement and rollout connection budgets.
