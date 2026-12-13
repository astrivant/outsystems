# OutSystems

[![Python runtime line coverage](https://astrivant.github.io/outsystems/badges/coverage.svg)](https://astrivant.github.io/outsystems/badges/coverage.json)

OutSystems uses the fictional Relay Supply storefront to demonstrate read/write service placement with a small electronics
storefront. Its local preview uses browser-owned inventory; the GKE deployment sends
bounded work through separate Windows IIS services to a persistent SQL Server.
Independent node groups make each tier's capacity and bottlenecks visible.

<!-- toc:start -->
**Table of contents**

- [Quick start](#quick-start)
- [OutSystems architecture](#outsystems-architecture)
- [Python API client](#python-api-client)
- [Operations](#operations)
- [Validation](#validation)
- [Repository layout](#repository-layout)
- [License](#license)
<!-- toc:end -->

## Quick start

Use Node 24.22.3 and the committed npm lockfile. The pinned Helm documentation
generator supports the Node 24 release line:

```bash
npm ci
npm test
npm run dev
```

`npm run build` produces `dist/`. GitHub Pages and the Linux nginx image use
`pkg/frontend/static/runtime.json` with simulated inventory. The Windows image selects live
same-origin APIs through its own `runtime.json`. The UI displays the selected mode.

## OutSystems architecture

```mermaid
flowchart LR
    browser[Browser or bounded load] --> edge[Public HTTPS Gateway]
    edge --> read[Windows IIS read tier]
    edge --> write[Windows IIS write tier]
    read --> primary[Persistent SQL writer]
    write --> primary
    read -. configured readable replica .-> replica[Optional SQL reader]
    cloud[Cloud foundation] --> network[Shared VPC / separate generator NAT]
    network --> cluster[OutSystems-owned regional GKE]
```

Cloud owns the project, state bucket, networking, node identities and scoped
registry access. This repository owns the cluster and independent role pools in
[`terraform/projects/outsystems/cluster`](terraform/projects/outsystems/cluster). The SQL reader
and writer pools have separate autoscaler bounds. A readable replica requires
configured replication and readiness evidence before traffic moves to it.

The IIS surrogate exposes catalog reads, orders, stock adjustments and durable receipts.
The [Python client](pkg/outsystems-client/README.md) provides pooled sync/async calls
and bounded traffic generation. Writes accept UUID retry identities and perform
atomic stock changes. See the [API contract](docs/api.md) for routes and outcomes. SQL logins have separate read and write grants. See
[`services/iis`](services/iis) for the handlers, parameterized queries and bootstrap.
Operational endpoints stay outside the public Gateway route allowlist.

The optional [queued runtime](services/api/README.md) adds Linux read APIs,
Kafka-backed write admission, Dragonfly reads and durable SQL collectors.
[`values-queued.yaml`](helm/outsystems/references/values-queued.yaml) renders their
independent KEDA deployments and Gateway routing. Existing Kafka and Dragonfly
services, protected role credentials and explicit dependency egress are required.
See [delivery acceptance](docs/delivery.md) for publication and rollout gates.

## Python API client

With Python 3.14 or 3.15, install the standalone library from this checkout:

```bash
python -m pip install ./pkg/outsystems-client
```

Set `OUTSYSTEMS_BASE_URL` to your deployment, then use `Client.from_env()` or
`AsyncClient.from_env()` to read inventory, place orders and correct stock. The
[client guide](pkg/outsystems-client/README.md) covers durable completion, retry
identities, split read/write endpoints and the thread/async load-test adapters.

## Operations

- [PID-controlled IIS concurrency and outer autoscaling](docs/adaptive-concurrency.md).
- [Load profiles, weak/strong scaling and the traffic-latency map](docs/load-studies.md).
- [Bundled CRDs and values-controlled custom resources](docs/crd-bootstrap.md).
- [Service images and native operating guides](services/README.md).
- [Terraform ownership and rollout](terraform/README.md).
- [Helm configuration](helm/outsystems/README.md).
- [Six-hour database archives and manual restore](docs/database-recovery.md).
- [Delivery and remaining acceptance](docs/delivery.md).

The manual `release.yml` workflow accepts verified version tags and publishes
platform-qualified Linux/nginx and Windows/IIS images to the existing private
registry. Its protected environment receives `OUTSYSTEMS_CONFIGURATION` from Cloud's
`projects configure-outsystems` command after the foundation has been deployed.
Release signing, remote permission tests and the paid deployment gate are part
of the delivery acceptance described in the linked guide.

## Validation

Infrastructure tooling uses Python 3.14 or 3.15 (the study runtime is 3.15.2),
Poetry 2.5.1, Terraform 1.16.6 and Helm 4.3.1. Install the locked development group
with `poetry sync`, then run `poetry run pre-commit run --all-files` from this
checkout. The chart documentation generator uses Node 24.22.3; frontend CI also
exercises Node 26.13.1. `Brewfile` lists the native contributor tools.

The check CLI streams child output and writes bounded INFO diagnostics to stderr.
Use `poetry run python -m scripts.check helm --debug` for an individual stage;
`source`, `terraform` and `docs` select the other boundaries. Checks operate on
synthetic inputs and mock providers.


```bash
npm test
npm run build
npx playwright install chromium firefox
npm run test:e2e
python scripts/refresh-roots.py --check
terraform -chdir=tests/terraform test
helm lint helm/outsystems
```

Local browser tests cover desktop/mobile Chromium and Firefox. Native Windows CI
compiles and probes the IIS handlers, then runs twenty browser-to-IIS-to-SQL tests
against a disposable SQL Server Express instance. The
[Windows acceptance guide](tests/e2e/iis/README.md) covers setup, scoped SQL grants,
retry idempotency, outage recovery and cleanup. GKE acceptance separately checks
mixed-OS networking, private image pulls, Gateway routing, storage and placement
before changing the public application endpoint.


## Repository layout

| Path | Ownership |
| --- | --- |
| `pkg/frontend/` | Frontend HTML, Vite configuration, behavior and static inputs |
| `services/iis/`, `services/nginx/`, `services/backup/`, `services/load/` | Service Dockerfiles, startup code and operating guides |
| `tests/` | Unit, browser, native container, chart, compiler and Terraform suites |
| `scripts/` | Maintained validation, compilation and documentation tools |
| `terraform/` | Workload modules and separately admitted deployment roots |
| `helm/outsystems/`, `helm/outsystems-restore/` | Workload chart, scheduled dumps and manual restore |
| `.config/` | Reviewed tool and public source locks |

The [test index](tests/README.md) documents each suite and its native platform.
Docker builds use the repository root as their context and select the appropriate
`services/<name>/Dockerfile` explicitly.

## License

Original code uses the [Apache License 2.0](LICENSE). Component notices remain beside their sources.
