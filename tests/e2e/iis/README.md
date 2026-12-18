# Windows IIS and SQL acceptance

This suite follows an order from Chromium or Firefox, through the built IIS
storefront and its separate read/write handlers, into a real SQL Server 2022
Express database. Persisted effects are queried independently through Windows
integrated authentication.

<!-- toc:start -->
**Table of contents**

- [Run on Windows](#run-on-windows)
- [Request path and coverage](#request-path-and-coverage)
- [Ownership, credentials and cleanup](#ownership-credentials-and-cleanup)
- [Local checks and deployment acceptance](#local-checks-and-deployment-acceptance)
- [Upstream contracts](#upstream-contracts)
- [Python API acceptance](#python-api-acceptance)
<!-- toc:end -->

## Run on Windows

Use a disposable, elevated Windows Server 2022 VM with Windows Docker and LTSC
2022 process isolation, Chocolatey, Node 24.22.3 and PowerShell 7.4+ for linting. Run
from the repository root in Windows PowerShell 5.1:

```powershell
npm ci
npm run build
npx playwright install chromium firefox
pwsh -NoLogo -NoProfile -File scripts/ci/Test-PowerShell.ps1
./scripts/ci/Start-WindowsDocker.ps1
docker build --isolation=process --file services/iis/Dockerfile --tag relay-demo:iis .
./tests/e2e/iis/Test-EndToEnd.ps1 -Image relay-demo:iis
```

The harness installs the pinned Chocolatey SQL Express package using
`sql/configuration.ini`, then generates two independent application credentials.
Before invoking the installer, the fixture selects an existing healthy fixed NTFS
volume with at least 6 GiB free and 512-byte or 4096-byte sectors. It checks the
larger physical atomicity/performance value reported by `fsutil`, then places
instance templates, system databases, user data/logs and tempdb beneath one
owner-bound root. An unavailable compatible volume stops setup before installation.
The journal retains that root for filtered failure diagnostics. This follows
[Microsoft's sector-size guidance](https://learn.microsoft.com/en-us/troubleshoot/sql/database-engine/database-file-operations/troubleshoot-os-4kb-disk-sector-size).

It executes the production `SqlBootstrap` PowerShell runner against the canonical
SQL resources in `pkg/outsystems/sql/`.
Its SQL instance name is unique per run. `sa` remains disabled; the local Windows
account administers only this fixture. SQL uses a 512 MiB buffer-pool ceiling and a maximum query parallelism
of two. Each IIS role uses a two-connection pool.

`-SqlPort`, `-SqlHostAddress`, `-GatewayAddress`, `-GatewayPort`, `-Network` and `-Image` override
fixture placement. The gateway address accepts loopback IPv4. SQL and gateway
ports require unused values. Container endpoints come from Docker network
inspection. The SQL address comes from the host default-route interface, or an explicit
owned-address override. The firewall scopes that listener to the NAT subnet and
its own host address for source translation. The container probe records TCP
completion and numeric socket errors before authenticated SQL acceptance. Use `-Verbose` for native diagnostics.

## Request path and coverage

Vite's existing proxy support provides the test-only same-origin gateway:
`browser -> gateway -> IIS read or IIS write -> host SQL Express`.
The `/demo/write` rule precedes the `/` fallback; all HTML, runtime configuration,
assets and API responses come from the built IIS containers. The suite exercises
actual handlers and SQL transactions without API response interception.

Chromium and Firefox each run desktop and phone viewports. One Playwright worker
serializes five cases per project, for twenty tests. Every case resets synthetic
inventory and orders on its verified SQL instance before starting.

| Case | Checked outcome |
| --- | --- |
| Browser order and reload | UI stock and independently queried SQL rows retain the accepted order |
| Concurrent duplicate requests | One stock decrement and one order; conflicting UUID reuse receives 409 |
| IIS roles and SQL grants | Wrong-role routes receive 404, invalid input receives 400, effective database grants stay scoped |
| Stock exhaustion | Five available items produce five orders; the next write receives 409 and preserves zero stock |
| Database outage and restart | Both IIS roles stay live, readiness receives 503, the UI disables orders, and service resumes after SQL recovery |

The stock-exhaustion case measures an inventory business rule. Connection pressure
and throughput measurements belong to the separate load study.

## Ownership, credentials and cleanup

The credential-free `.cache/iis-e2e/state.json` journal binds an owner, SQL instance
and port. Each data operation checks the connected SQL instance before changing
rows. Containers carry the same owner label. Cleanup removes those containers and
the firewall rule, then stops the named SQL service. The SQL installation and data
remain on the disposable host until its VM is discarded. Use a fresh VM for each
complete installation run.

Generated passwords stay in the harness's memory and each container's runtime
configuration until container removal. Docker receives variable names as arguments;
password values remain in the child environment. Browser processes receive endpoint
coordinates and the journal path after SQL credentials have been removed from their
environment. This fixture reads zero cloud, registry or deployed-database credentials.
The journal and generated installer configuration stay outside uploaded evidence.

The harness uses `finally` cleanup; the workflow also runs an unconditional cleanup
step after failures and cancellation. To retry that cleanup manually from the root:

```powershell
./tests/e2e/iis/Stop-Fixture.ps1
```

Failure traces, screenshots, JUnit, filtered SQL setup diagnostics and bounded container logs go to the ignored
`.cache/iis-e2e/evidence/` directory. CI retains them for one day. They contain only
synthetic fixture traffic. The paused SQL test restarts its owned service in its own
`finally` block; fixture cleanup remains responsible for interruption recovery.

## Local checks and deployment acceptance

macOS and Linux run `npm run lint`, `npm test`, `npm run build` and the preview
browser suite. With PowerShell 7.4+ available, the same pinned analyzer runs through
`scripts/ci/Test-PowerShell.ps1` and the PowerShell pre-commit hook. These checks
validate source contracts. The Windows job executes the SQL and IIS runtime tests.

This native fixture uses a Windows-hosted SQL engine and a test-only Vite gateway.
The GKE rollout separately verifies its Linux SQL image, mixed-OS networking,
Gateway configuration, image identities, persistent volumes and scaling behavior.

## Upstream contracts

- [SQL Server command-line installation](https://learn.microsoft.com/en-us/sql/database-engine/install-windows/install-sql-server-from-the-command-prompt).
- [SQL Server authentication modes](https://learn.microsoft.com/en-us/sql/database-engine/configure-windows/change-server-authentication-mode).
- [Pinned Chocolatey package](https://community.chocolatey.org/packages/sql-server-express/2022.16.0.20260305).
- [Vite proxy behavior](https://vite.dev/config/server-options#server-proxy).
- [Playwright web-server lifecycle](https://playwright.dev/docs/test-webserver).

## Python API acceptance

CI installs `pkg/outsystems-client` in an isolated environment and passes its Python
interpreter through `Test-EndToEnd.ps1 -ClientPython <interpreter>`. Before browser
acceptance, the same disposable IIS/SQL fixture exercises stock corrections, orders,
idempotent replay, durable rejection and thread/async catalog traffic. The sequence
restores its starting stock so browser cases retain their existing baseline.
The opt-in local entrypoint is `python -m pytest tests/client/test_live.py --live-api -q`
with the fixture's `IIS_E2E_*_URL` environment inputs.

The native smoke fixture gives `/startupz` a monotonic 120-second cold-start
budget and at most 30 requests. Later storefront and asset probes retain their
short five-attempt budget. Per-request timeouts and exponential waits fit inside
the remaining budget. Container diagnostics retain original Docker timestamps,
so initialization progress can be compared with probe failures. Permanent trust
and protocol failures terminate immediately.
