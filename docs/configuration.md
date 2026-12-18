# Runtime and deployment configuration

<!-- toc:start -->
**Table of contents**

- [Queued API and collectors](#queued-api-and-collectors)
- [Windows IIS](#windows-iis)
- [Python clients and load generators](#python-clients-and-load-generators)
- [Recovery](#recovery)
- [Deployment and publication](#deployment-and-publication)
- [Contributor tooling](#contributor-tooling)
<!-- toc:end -->

Each runtime resolves its environment once, validates the selected role, and passes
explicit settings to its adapters. The browser preview uses the synthetic
[`runtime.json`](../pkg/frontend/static/runtime.json); it starts without remote
credentials. Helm values own deployment settings and reference protected Secrets.

## Queued API and collectors

[`Settings.read`](../pkg/outsystems/configuration.py) consumes the package-owned
[`env`](../pkg/outsystems/__init__.py) snapshot. Explicit input mappings support
embedding and tests. Serving and collector roles use separate SQL identities;
bootstrap uses its own administrator identity.

| Input | Default or requirement | Responsibility |
| --- | --- | --- |
| `SQL_SERVER` | Required | Selected SQL endpoint |
| `SQL_PASSWORD` | Required for API and consumer | Role-specific database password |
| `SQL_ADMIN_PASSWORD` | Required for bootstrap | Administrator credential confined to initialization |
| `SQL_TRUST_SERVER_CERTIFICATE` | `false` | Explicit development certificate-trust override |
| `KAFKA_BOOTSTRAP_SERVERS` | Required for API and consumer | Broker discovery endpoints |
| `KAFKA_TOPIC` | `orders` | Durable work topic |
| `KAFKA_DEAD_LETTER_TOPIC` | `orders-invalid` | Invalid-event destination |
| `KAFKA_GROUP_ID` | `outsystems-collectors` | Consumer ownership group |
| `KAFKA_SECURITY_PROTOCOL` | `SSL` | TLS transport; `PLAINTEXT` is an explicit fixture setting |
| `KAFKA_SSL_CA_PEM` | Required with runtime SSL | Broker certificate authority |
| `KAFKA_SSL_CERT_PEM` | Required with runtime SSL | Role-specific client certificate |
| `KAFKA_SSL_KEY_PEM` | Required with runtime SSL | Matching private key |
| `CACHE_HOST` | `dragonfly` | Read-cache endpoint |
| `CACHE_PORT` | `6379`, range 1-65535 | Cache listener |
| `CACHE_PASSWORD` | Empty by default | Optional cache authentication |
| `CACHE_TTL_SECONDS` | `2`, range 1-30 | Maximum configured catalog freshness interval |
| `OUTSYSTEMS_BIND_ADDRESS` | `0.0.0.0` | Application and consumer operational listener interface |
| `PORT` | `8080`, range 1-65535 | Operational/application listener port |
| `OUTSYSTEMS_HTTP_THREADS` | `2`, range 1-16 | Business-request ceiling; the runtime adds one operational HTTP worker |
| `OUTSYSTEMS_STACK` | `outsystems` | Logical metric label matching `[a-z][a-z0-9-]{0,47}` |

Application configuration retains private values in memory. Connection strings and
TLS material are excluded from settings representations and operational logs.
An environment variable delivers a value to a process; the supplying Secret store
and deployment encryption configuration own its persisted protection.

## Windows IIS

The [IIS runtime-input table](../services/iis/README.md#runtime-inputs) defines
listeners, automatic process selection and the pod SQL budget. The process planner
resolves those inputs before starting workers. Its derived
`IIS_WORKER_PROCESSES_EFFECTIVE` and `IIS_SQL_POD_CONNECTION_BUDGET` observations
establish startup readiness; `SQL_MAX_POOL_SIZE` supplies each worker's share.

The [admission guide](adaptive-concurrency.md) maps `iis.runtime.admission` to
`IIS_ADMISSION_*`. Mode defaults to `pid`; `static` supplies the comparison.
Standalone defaults are minimum 1, initial 2 capped by the SQL share, maximum step 1,
queue 128 and one-second windows. Read/write latency targets default to 250/500 ms.
Gains default to proportional 0.8, integral 0.2 and derivative 0.05, with a 0.05
normalized deadband and 0.9 CPU/memory ceilings. The central handler snapshot also
uses `SQL_TARGET_ROLE` as a bounded dependency metric label. Helm values provide
these settings explicitly and expose their generated parameter table.

## Python clients and load generators

The [client configuration table](../pkg/outsystems-client/README.md#configuration-and-operating-bounds)
defines gateway/read/write precedence and timeout, connection and retry limits.
Explicit configuration takes precedence over environment construction. Its
`IIS_E2E_*` fallbacks support the disposable Windows fixture. The client retains
URL mount prefixes, validates empty inputs and uses explicit TLS/proxy behavior.

| Load input | Default or requirement | Responsibility |
| --- | --- | --- |
| `OUTSYSTEMS_LOAD_ALLOW_WRITES` | Required value `true` for write traffic | Admit synthetic mutations on the selected fixture |
| `OUTSYSTEMS_PROMETHEUS_URL` | Required for measured strong/weak scaling | Query the configured Prometheus boundary |
| `OUTSYSTEMS_CAPACITY_QUERY` | Required for measured strong/weak scaling | Observe actual selected service capacity |
| `OUTSYSTEMS_BENCHMARK_BIND_ADDRESS` | `0.0.0.0` | Load metric listener interface |
| `OUTSYSTEMS_BENCHMARK_PORT` | `9090` | Load metric listener port |
| `POD_NAME`, `POD_NAMESPACE` | Downward API in chart Jobs | Verify that Prometheus observed the load exporter |

CLI options select the profile, capacity coordinate/unit, PID/static controller,
async/threaded client, trial, seed and output report. Warmup, deadline and metric
hold are bounded. See the [load-study commands](load-studies.md) for the complete
measurement procedure. Reports contain aggregate synthetic traffic and resource
observations; credentials and request headers stay outside reports.

## Recovery

[`BackupSettings.read`](../pkg/outsystems/backups/configuration.py) validates its
inputs for dump, inspect, prepare and restore independently.

| Input | Default or requirement | Responsibility |
| --- | --- | --- |
| `OUTSYSTEMS_BACKUP_BUCKET` | Required for object-storage operations | Separate database archive bucket |
| `OUTSYSTEMS_BACKUP_PREFIX` | `database` | Object namespace for archive manifests and payloads |
| `SQL_DATABASE` | `outsystems` | Database selected for dump/restore |
| `SQL_SERVER`, `SQL_PASSWORD` | Required for SQL operations | Selected recovery SQL target and credential |
| `SQL_USER` | `sa` | Recovery database identity |
| `SQL_TRUST_SERVER_CERTIFICATE` | `false` | Explicit development certificate-trust override |
| `OUTSYSTEMS_BACKUP_SPOOL` | `/var/opt/mssql/backup` | Absolute shared SQL backup workspace |
| `OUTSYSTEMS_BACKUP_TIMEOUT_SECONDS` | `3600`, range 1-14400 | Per-operation SQL timeout |
| `OUTSYSTEMS_BACKUP_MAX_BYTES` | `34359738368`, range 1-1099511627776 | Maximum admitted native backup size |

Google's Application Default Credentials select the object-storage identity.
Deployed Jobs use their scoped Workload Identity binding. Restore also requires an
explicit manifest, matching database confirmation and write-quiescence contract.
The [recovery guide](database-recovery.md) defines retention, chain verification,
manual restore and cleanup.

## Deployment and publication

Terraform roots consume declared variables, with project/network/state identifiers
provided by the external foundation. The [Terraform guide](../terraform/README.md)
defines ownership and root commands. Helm combines chart defaults, categorical
reference values and protected environment overrides in that order; later values
files override matching earlier keys. Map values merge recursively and list values
are replaced according to Helm's standard merge behavior.

`GKE_LAB_CONFIGURATION` is the protected publication/deployment binding delivered
through the [release contract](delivery.md). GitHub supplies event/ref identifiers;
operator inputs select the immutable source and approved environment. Staged source
and synthetic render checks require zero cloud credentials. Registry publication,
remote plans, applies and load Jobs have their own admitted entrypoints.

## Contributor tooling

[`Brewfile`](../Brewfile) declares native macOS prerequisites. The npm and Poetry
lockfiles own language dependencies. The README includes the
[complete setup command](../README.md#validation). Linux contributors supply Go,
Node, Poetry, Helm, kubectl and the other selected check tools through their
platform package managers, then use the same project-owned setup operation:

```bash
npm ci
poetry sync
poetry run python -m scripts.tools --install-terraform
export PATH="$PWD/.cache/tools/bin:$PATH"
CHECKPOINT_DISABLE=1 terraform version
```

[`.config/native-tools.json`](../.config/native-tools.json) owns exact Go,
Terraform, [TFSwitch](https://tfswitch.warrensbox.com/usage/commandline/) and
[TFLint](https://github.com/terraform-linters/tflint) versions.
TFSwitch is the maintained release selector used by the setup command. Go installs
its pinned module with checksum verification and repository-local build/module
caches. TFSwitch then verifies the Terraform archive through its checksum and
signature workflow; the setup command checks the resulting CLI version.
CI reads the same pin before its native Terraform setup action.

The operation creates `.cache/tools/bin/terraform` and stores downloaded releases
and recent-version metadata beneath `.cache/tools/`. Its child process uses
`.cache/tools/tfswitch-home` for configuration and fallback paths. The parent shell,
user settings and global executable links retain their existing state. `TF_*`
installer overrides are excluded from this child; the declared project pin owns
selection. A failure or timeout propagates after owned-process cleanup.

Use `poetry run python -m scripts.tools --debug` to inspect bounded version
resolution diagnostics. `--github-output` writes those same validated pins to the
GitHub-provided command file. It resolves versions without installing tools unless
`--install-terraform` is selected.

`poetry run python -m scripts.tools --lint-terraform` installs the pinned TFLint
module through the same public Go cache and checks every maintained module/project
root plus the synthetic Terraform test root. The Terraform check stage runs this
operation before initialization and validation. Its explicit
[configuration](../.config/tflint.hcl) selects bundled language rules and inspects
each source root independently. The plugin directory stays under `.cache/tflint/`;
provider-rule downloads and cloud credentials remain outside this source-only gate.

Schema-source retrieval also uses an isolated child environment. Git hook repository
selectors and indexed Git configuration overrides are removed from that child so
cache initialization, sparse checkout and metadata queries stay confined to the
selected cache. The owning process retains cancellation and timeout cleanup. This
compatibility boundary can be removed when the upstream sparse-cache API accepts
an explicit isolated environment; `tests/schemas/test_git.py` preserves the contract.
