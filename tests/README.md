# Test suites

<!-- toc:start -->
**Table of contents**

- [Browser tests](#browser-tests)
- [Kubernetes compatibility](#kubernetes-compatibility)
- [Native Terraform plans](#native-terraform-plans)
- [Container tests](#container-tests)
- [Python client](#python-client)
<!-- toc:end -->

Tests are grouped by the behavior they exercise. The implementation stays under
`pkg/frontend/`, `scripts/`, `services/` and `terraform/`; test cases, probes and synthetic
fixtures live together here.

| Directory or entrypoint | Evidence | Supported execution |
| --- | --- | --- |
| `unit/` | Frontend model and API contracts | `npm test` |
| `e2e/iis/` | Real SQL, separate IIS roles, persisted orders and dependency recovery | [Windows acceptance harness](e2e/iis/README.md) |
| `e2e/` | Desktop/mobile Chromium and Firefox behavior | `npm run build`, then `npm run test:e2e` |
| `services/nginx/` | Actual Linux image HTTP smoke test | Build the image, then `npm run test:nginx` |
| `services/iis/` | Actual Windows image and IIS handler smoke test | Native Windows CI or `Test-Service.ps1` on Windows |
| `crds/` | Compiler determinism and source/output admission | `poetry run python -m scripts.check source` |
| `helm/` | Chart properties and actual native resource schemas | `poetry run python -m scripts.check helm` |
| `backups/` | Archive integrity, interruption recovery and opt-in real SQL restore | [Recovery validation](../docs/database-recovery.md#verification-and-deployment) |
| `terraform/` | Mocked cluster/platform plans against the maintained modules | `poetry run python -m scripts.check terraform` |
| `fixtures/`, `test_processes.py`, `test_workflows.py` | Process cleanup and CI event boundaries | The source check entrypoint |

## Browser tests

From the repository root:

```bash
npm ci
npm run build
npx playwright install chromium firefox
npm run test:e2e
```

Playwright loads `tests/e2e/playwright.config.mjs`. Its web server uses the explicit
repository root, and failure traces/screenshots go under the ignored
`.cache/playwright/test-results/` directory. CI retains failure evidence for one day.
`tests/configuration.mjs` owns the test process's environment snapshot and root
resolution.

## Kubernetes compatibility

Schema selection settings live under [`.config/schemas/`](../.config/schemas/README.md).
Run `poetry run python -m scripts.schemas resolve` to freeze the latest three
published GKE minor/patch targets, then `poetry run python -m scripts.check helm`
to exercise every target. CI fans out those exact targets in parallel.

Third-party strict schemas and licenses remain in the ignored `.cache/schemas/`
cache. `tests/schemas/` covers feed selection, withdrawal handling, strict metadata
types and observation freshness. Helm properties and the native CRD validator
consume the same source-bound snapshot for each target.

## Native Terraform plans

The backend-free test root selects each implementation with Terraform's native
`run.module` support. Its provider declarations and signed lockfile are generated
from the platform root by `scripts/refresh-roots.py`. Each suite declares mock
providers and retains its existing assertions.

The maintained check initializes and validates the modules, deployment roots and
test root before running the cluster, platform and archive mocked plans. To execute only the cluster
suite after that setup:

```bash
terraform -chdir=tests/terraform test -filter=cluster.tftest.hcl
```

Platform fixtures live in `terraform/fixtures/`, beside the cases using them.

## Container tests

See the [service guides](../services/README.md) for complete build commands and
platform prerequisites. Linux smoke tests support `--debug`; Windows probes use
PowerShell's `-Verbose` switch. Each smoke test owns and removes its disposable
container. The [Windows SQL acceptance suite](e2e/iis/README.md) adds actual SQL
transactions and four browser/viewport projects in native CI. Mixed-OS networking
and the deployed Gateway receive separate GKE acceptance during the approved rollout.

## Python client

`poetry run pytest tests/client -q` covers sync and async clients, mixed traffic,
queue-versus-completion accounting, replay identities and actual Flask routes.
`poetry run pytest tests/client/test_native.py --native-sql -q --log-cli-level=INFO`
uses a disposable SQL Server to test concurrent replays, stock bounds and client
receipt polling. Docker and native SQL client libraries are prerequisites. The
[client guide](../pkg/outsystems-client/README.md) describes runtime use.
