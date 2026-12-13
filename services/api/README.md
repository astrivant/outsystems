# Queued runtime

The Linux runtime admits work to Kafka, serves cache-backed SQL reads, and commits
consumer work before acknowledging its Kafka offset. The same immutable image
runs either `outsystems api` or `outsystems consumer`. Read and write-admission
API pods scale independently; consumers scale with the downstream SQL budget.

<!-- toc:start -->
**Table of contents**

- [Local installation](#local-installation)
- [Container execution](#container-execution)
- [Helm delivery](#helm-delivery)
<!-- toc:end -->

## Local installation

From the repository root, with Python 3.14 or 3.15:

```bash
poetry sync
poetry run outsystems api --help
poetry run outsystems consumer --help
```

Supply configuration through your protected runtime environment, then select one
command. `--debug` enables bounded diagnostic logging on stderr.

| Input | Meaning |
| --- | --- |
| `SQL_SERVER`, `SQL_PASSWORD` | Selected SQL endpoint and scoped role credential |
| `KAFKA_BOOTSTRAP_SERVERS` | Bootstrap endpoints for the existing Kafka cluster |
| `KAFKA_SSL_CA_PEM`, `KAFKA_SSL_CERT_PEM`, `KAFKA_SSL_KEY_PEM` | Role-scoped mutual TLS identity |
| `CACHE_HOST`, `CACHE_PORT`, `CACHE_PASSWORD` | Existing Dragonfly cache connection |
| `KAFKA_TOPIC`, `KAFKA_DEAD_LETTER_TOPIC`, `KAFKA_GROUP_ID` | Stable topic and group configuration |
| `OUTSYSTEMS_BIND_ADDRESS`, `PORT`, `OUTSYSTEMS_HTTP_THREADS` | Listener interface, port and business-worker ceiling (1-16) |
| `OUTSYSTEMS_STACK` | Bounded logical telemetry label |

`Settings.read` in [`configuration.py`](../../pkg/outsystems/configuration.py)
validates the process snapshot. The API selects the read-only SQL login;
collectors select the write login. SSL is the Kafka default. The explicit
`KAFKA_SECURITY_PROTOCOL=PLAINTEXT` setting serves isolated local fixtures.
SQL certificate validation is enabled by default; the fixture-only
`SQL_TRUST_SERVER_CERTIFICATE=true` override relaxes that check.

## Container execution

With Linux Docker and the repository as the current directory:

```bash
docker build --platform linux/amd64 --file services/api/Dockerfile --target production --tag outsystems-api:local .
docker run --rm --read-only --tmpfs /tmp outsystems-api:local api --help
docker run --rm --read-only --tmpfs /tmp outsystems-api:local consumer --help
```

The development target defaults to CLI help. Both targets use UID 10001 and Tini.
Pass the same protected environment inputs to the actual service commands.
`/healthz` is local liveness, `/readyz` is Kafka admission or collector readiness,
and `/readyz/read` checks the SQL read capability. `/metrics` and `/status` stay
private. SIGTERM closes admission, joins the consumer, drains the owned HTTP
pool, and closes the Kafka and cache clients. Partial startup follows the same
ownership cleanup.

## Helm delivery

The chart's [`values-queued.yaml`](../../helm/outsystems/references/values-queued.yaml)
is a synthetic render reference. Its image digests and Secret names require
replacement through protected deployment inputs. Run this credential-free check:

```bash
helm template example helm/outsystems -f helm/outsystems/references/values-queued.yaml
```

Provide three distinct configuration Secrets in the application namespace for
read, write-admission and collector processes. Provision the Kafka topics and
role ACLs, Dragonfly, TLS identities, and SQL schema before admitting traffic.
The chart consumes these existing dependencies through explicit references and
egress rules. Backing Kafka and Dragonfly operator installation remains a separate
deployment prerequisite.

`queued.routeTraffic` sends only the Gateway's business API allowlist to the
queued services. Static assets remain on IIS. Every queued role has its own KEDA
resource triggers and optional Prometheus pressure query. A collector query should
measure retained lag for its exact group and topic. Keep its ceiling within the
topic partition count. The chart admits SQL connections using all role ceilings,
rollout surge, worker counts and the administrative reserve together.

The 90-second default termination budget covers listener drain, producer flush
and bounded SQL work. Verify consumer-group leave timing against the deployed
broker before reducing it. The current release pipeline holds private uploads
until signing lifecycle enrollment is complete; see [delivery](../../docs/delivery.md).

The runtime adds one operational Waitress worker to `OUTSYSTEMS_HTTP_THREADS`.
Business requests acquire a bounded request-lifetime permit and receive HTTP 503
when every business slot is occupied. The reserved execution capacity keeps
`/status` and `/metrics` responsive during occupied business work. Both endpoints
read process-local snapshots, including `inflight` and `queued` counts.

The versioned contract is available at `/openapi.json`. API instances include
business and operational routes; collector instances serve the operational contract.
