# Load runner

The load image runs chart-owned study profiles through the public OutSystems client.
Async and threaded transports share the same work semantics and immutable run report.

<!-- toc:start -->
**Table of contents**

- [Build and inspect](#build-and-inspect)
- [Operate](#operate)
<!-- toc:end -->

## Build and inspect

From the repository root, using a Linux Docker engine:

```bash
docker build --platform linux/amd64 --progress=plain \
  --file services/load/Dockerfile --target production --tag outsystems-load:local .
docker run --rm --platform linux/amd64 --read-only --tmpfs /tmp \
  outsystems-load:local benchmark --help
```

`--target development` retains the same explicit CLI with help as its default.
The final image contains installed wheels, a dedicated UID/GID 10001 and Tini as PID 1.
Chart profiles are mounted at runtime. The benchmark dependency group stays separate
from the database-recovery image's runtime installation.

## Operate

Use the chart's manual Job rather than running a detached, unowned generator.
[Load studies](../../docs/load-studies.md) covers private endpoint inputs, write admission,
capacity queries, matching trials, dashboards and shutdown. Linux/amd64 matches the
current GKE pools and the SQL-client dependency's supported runtime wheels.
