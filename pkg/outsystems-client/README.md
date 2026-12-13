# OutSystems client

Use the same typed Python API in an application, an async service, or a load generator.
Pooled HTTP connections and immutable work identities connect catalog reads, orders,
stock corrections and durable receipts across the queued Python API and direct IIS API.

<!-- toc:start -->
**Table of contents**

- [Install](#install)
- [Orders and inventory](#orders-and-inventory)
  - [Async services](#async-services)
  - [Retry identities and completion](#retry-identities-and-completion)
- [Traffic for load tests](#traffic-for-load-tests)
- [Configuration and operating bounds](#configuration-and-operating-bounds)
- [Validation](#validation)
- [Observe HTTP attempts](#observe-http-attempts)
- [License](#license)
<!-- toc:end -->

## Install

From an OutSystems checkout, with Python 3.14 or 3.15:

```bash
python -m pip install ./pkg/outsystems-client
python -c "from outsystems_client import Client, AsyncClient"
```

For contributor tooling and the test framework, run `poetry sync` at the repository
root. The client is an editable benchmark dependency; its standalone wheel needs
HTTPX, attrs and cattrs. Server, SQL and Kubernetes dependencies stay in the application.

## Orders and inventory

Supply `OUTSYSTEMS_BASE_URL` through your application's environment. The caller owns
and closes the client. Reuse one instance across calls or worker threads.

```python
from outsystems_client import Client

with Client.from_env() as client:
    inventory = client.catalog(fresh=True)
    order = client.wait(client.order(inventory[0].id))
    print(order.state, order.stock)
    restock = client.wait(client.adjust_stock(inventory[0].id, 10))
    print(restock.state, restock.stock)
```

`adjust_stock` accepts a positive restock or negative correction for an existing
catalog item. The current server catalog contains `airwave`, `field` and `link`.
A stock boundary rejection returns `state="rejected"` and the decision's stock.
The catalog lifecycle stays separate from stock management.

### Async services

Reuse an `AsyncClient` within one event loop and close it through its async context:

```python
from outsystems_client import AsyncClient


async def order_item(item_id: str) -> None:
    async with AsyncClient.from_env() as client:
        result = await client.wait(await client.order(item_id))
        print(result.state, result.stock)
```

Async task cancellation propagates through active HTTP calls and response cleanup.
The client leaves application logging and event-loop ownership with the caller.

### Retry identities and completion

Each new write generates one UUID before its first HTTP attempt. Transport failures
and HTTP 429/502/503/504 use bounded exponential retries with that exact identity and
payload. A server `Retry-After` beyond the configured retry-delay ceiling returns an
error so the caller can schedule a later retry.

For durable application retries, create and persist your `WorkRequest` before delivery:

```python
from outsystems_client import Client, WorkRequest
from outsystems_client.exceptions import ClientError

work = WorkRequest("field")
with Client.from_env() as client:
    try:
        result = client.wait(client.submit(work))
    except ClientError as error:
        print(error.status_code)
        # Retain work.request_id with the application job, then reuse this same work.
        raise
```

`202 queued` means broker admission or a pending receipt. `wait` polls the read tier
until a SQL-backed `complete` or `rejected` decision arrives. `receipt(work)` resumes
observation after a restart. Receipts validate identity, item and adjustment delta.
The client also accepts the stock-only completion response from earlier IIS images.

`ClientError` covers HTTP failure; `TransportError` retains uncertain delivery;
`ProtocolError` rejects malformed or mismatched responses; `CompletionTimeout`
retains work still queued at the polling deadline. Write errors retain `error.work`.
Work identities have separate order and inventory-adjustment scopes.

## Traffic for load tests

Use the public `outsystems_client.traffic` adapter in the load framework. Generate
inputs once, then pass the same cases to each implementation being compared:

```python
import logging
from outsystems_client import Client
from outsystems_client.traffic import generate, run

logging.basicConfig(level=logging.INFO)
cases = generate(["airwave", "field", "link"], 100, seed=7, read_fraction=0.8)
with Client.from_env() as client:
    report = run(client, cases, concurrency=4)
    print(report.summary())
```

`generate` fixes the traffic shape with a local seed and creates a fresh write UUID
namespace for every run. Pass an explicit `run_id=UUID(...)` to reproduce write
identities when testing replay. Fresh performance runs need fresh namespaces to
exercise new SQL effects.

`run` uses a bounded thread pool. `await run_async(client, cases, concurrency=4)`
uses a fixed set of async workers. Both preserve input ordering, retain per-case
latency, and distinguish reads, durable completions, rejections, queue admissions
and failures. `completion=False` measures admission throughput. The default waits
for durable decisions; `successful_per_second` counts reads and completed writes.
The adapter bounds runs to 100,000 cases and 1,024 workers. Applications can also
construct `Case(WorkRequest("field", delta=10))` for explicit correction traffic.

Thread cancellation cancels queued futures and joins active calls. Async cancellation
cancels the task group and awaits its workers. Per-call and polling bounds govern
active request drainage.

## Configuration and operating bounds

Construct `Configuration` explicitly or call `Client.from_env()` / `AsyncClient.from_env()`.
The package snapshots the environment once; pass a mapping to `from_env(source)` for
application-owned configuration or refreshed values.

| Input | Default and meaning |
| --- | --- |
| `OUTSYSTEMS_BASE_URL` | Required gateway URL, falling back to `IIS_E2E_GATEWAY_URL` |
| `OUTSYSTEMS_READ_URL` | Optional read-tier override, falling back to `IIS_E2E_READ_URL` |
| `OUTSYSTEMS_WRITE_URL` | Optional write-tier override, falling back to `IIS_E2E_WRITE_URL` |
| `OUTSYSTEMS_CLIENT_TIMEOUT_SECONDS` | `5`, HTTPX per-I/O timeout |
| `OUTSYSTEMS_CLIENT_CONNECTIONS` | `16`, connection and keepalive ceiling |
| `OUTSYSTEMS_CLIENT_ATTEMPTS` | `3`, attempts per HTTP call |

Explicit empty endpoints fail validation. URL mount prefixes are preserved.
`Configuration(headers=...)` accepts application-owned authorization headers and
copies them privately. `Configuration(tls=...)` accepts a custom `SSLContext` for
certificate authorities or mutual TLS. Default TLS uses certificate verification.
The client uses explicit endpoint configuration and ignores ambient proxy settings.
Redirects return an error rather than changing the configured destination.

Responses have a 1 MiB decoded byte ceiling by default. INFO logs contain operation,
status and attempt counts; enable the `outsystems_client` logger's DEBUG level through
your application's logging configuration. Endpoint URLs, headers, payloads and work
identities stay out of client diagnostics. Third-party logging remains caller-owned.

`wait(timeout=30, interval=0.25)` checks a monotonic deadline between HTTP calls.
An active call can extend beyond the polling deadline by its own attempts and
per-I/O timeouts. [HTTPX timeout semantics](https://www.python-httpx.org/advanced/timeouts/)
and [connection-pool limits](https://www.python-httpx.org/advanced/resource-limits/)
explain those transport bounds.

## Validation

From the repository root:

```bash
poetry run pytest tests/client -q
poetry run pytest tests/client/test_native.py --native-sql -q --log-cli-level=INFO
```

The first command covers mock transports, actual Flask routes, strict work envelopes,
bounded traffic, retry identity, response budgets and async cancellation. The second
starts a disposable Linux/amd64 SQL Server on a Docker host and proves concurrent
idempotency, stock corrections, durable rejection and end-to-end client receipts.
Native Windows CI compiles the IIS handler and exercises its database-backed API.

## Observe HTTP attempts

Both constructors accept `observe=callback`. The callback receives an immutable
`outsystems_client.observations.HttpSample` for every attempt, including HTTP refusal,
transport failure and bounded-response violations. It contains operation, status,
monotonic elapsed time and bounded timing/controller/budget headers. The callback runs
synchronously in the calling thread, so a shared sink owns its thread safety. Callback
failures propagate to its caller.

The [chart load runner](../../docs/load-studies.md) turns those samples into measured
service edges and retains missing header coverage. Application logging, metric registry
ownership and endpoint configuration stay with the integrating service.

## License

Original code uses the [Apache License 2.0](LICENSE). Component notices remain beside their sources.
