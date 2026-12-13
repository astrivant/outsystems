# OutSystems implementation

<!-- toc:start -->
**Table of contents**

- [OutSystems implementation](#outsystems-implementation)
<!-- toc:end -->

OutSystems uses Relay Supply as its synthetic storefront. The source checkout owns the browser preview, Windows/IIS and SQL services, queued Python runtimes, chart validation and measured load entrypoints. Preserve the three-card preview as an independent first run.

Read this entrypoint from the same source revision as the checkout; development and deployment workflows require that checkout. Start with `docs/configuration.md`, `docs/delivery.md` and `terraform/README.md`. The workload roots use `terraform/projects/outsystems/{cluster,platform}`. The external foundation supplies project, network, state and short-lived identity bindings. Each root uses its own GCS state prefix.

Service images belong under `services/<name>/Dockerfile` with repository-root build contexts. All test cases and synthetic fixtures live under `tests/`, including the Playwright configuration and the backend-free Terraform test root. Use `services/README.md` and `tests/README.md` for native execution commands.

Run `npm ci`, `npm test` and `npm run build` for frontend changes. Infrastructure changes also require Terraform formatting, locked-provider validation and mocked plan tests, Helm dependency restoration, chart schemas and hypothesis-helm checks. Use synthetic inputs for local tests. Keep account identifiers and credentials in protected runtime configuration.

Remote deployment, publishing, load and destruction have separate opt-in entrypoints and approval gates. Preserve one SQL primary, independently configured readable replicas, separate read/write node groups and volumes, and the connection-budget ceiling. Every rendered resource has an explicit namespace and workload class. Linux pools use Ubuntu; Windows pools use on-demand LTSC 2022.

Schema policy lives under `.config/schemas/`; upstream schema bodies stay ignored under `.cache/schemas/`. Resolve the GKE matrix once with `python -m scripts.schemas resolve`, then run `python -m scripts.check helm` across its latest three published minor/patch targets. Each worker uses the same frozen upstream source commit.

Keep generated files owned by their generators. Source and tests may be staged without creating a cluster, publishing an image or sending traffic. Report local checks, hosted checks and live acceptance separately.

The optional queued runtime uses `services/api/Dockerfile` for both API and consumer
commands. Its chart resources live under `templates/queued`, with a synthetic
reference at `helm/outsystems/references/values-queued.yaml`. Keep all replica
ceilings and rollout surge within the combined SQL connection budget. Kafka and
Dragonfly are existing dependency contracts; their backing deployments and topic
admission precede queued traffic. Preserve private operational listeners.

Run `python -m scripts.check security` for universal-lock dependency auditing.
Source checks include actionlint, JavaScript grammar, Markdown math and Mermaid
parsing. `python -m scripts.check source --coverage` produces scoped Python
coverage. Main publishes its badge through the existing Pages deployment.
