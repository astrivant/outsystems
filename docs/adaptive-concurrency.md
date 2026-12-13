# Adaptive IIS concurrency

The IIS read and write tiers use a bounded application request pool within every
worker process. PID adjusts its active-slot target to seek sustainable completed
work per second under a mean service-latency objective, CPU share and private-memory
share. The CLR continues to own its shared thread pool and asynchronous completions.
[Microsoft's managed-thread-pool guidance](https://learn.microsoft.com/en-us/dotnet/standard/threading/the-managed-thread-pool)
explains that shared ownership.

<!-- toc:start -->
**Table of contents**

- [Resource and ownership bounds](#resource-and-ownership-bounds)
- [Feedback law](#feedback-law)
- [Configure each tier](#configure-each-tier)
- [Observe and verify](#observe-and-verify)
<!-- toc:end -->

## Resource and ownership bounds

The existing process planner selects worker count from pod CPU, memory and SQL
budgets. For pod SQL budget $B$ and $P$ workers, each application pool has a hard
ceiling $M=\lfloor B/P\rfloor$. Thus $P M\le B$ even during feedback adjustment.
The chart's replica and rollout-surge validation also retains the database-wide
connection ceiling.

A worker starts at the configured initial hint capped by $M$. The pool owns a
bounded FIFO queue and a 100 ms queue-wait budget. Pressure returns HTTP 429 with
`Retry-After: 1`. A lease owns exactly one active slot; cancellation removes only
queued work, and repeated disposal releases once. Reducing the target allows
existing requests to drain. ASP.NET shutdown closes admission, releases queued
callers and leaves the host to drain bounded active SQL operations.

Health, status and metrics stay responsive outside business admission. SQL readiness
shares the SQL admission bound while business requests supply the tuning samples.

## Feedback law

Each sample window records admitted business completions, dependency failures,
mean service time, saturation and queue pressure. Service time excludes admission
waiting. Stock rejection is a completed business decision; dependency failure
triggers conservative backoff.

For target mean latency $L^*$ and measured mean $L_k$, normalized error is
$e_k=(L^*-L_k)/L^*$. The proposed slot change is

$$
\Delta c_k=K_p e_k+K_i I_k+K_d D_k,
\qquad
D_k=0.75D_{k-1}-0.25\frac{L_k-L_{k-1}}{L^*\Delta t_k}.
$$

Here $k$ indexes completed sample windows, $c_k$ is the active-slot target, and
$\Delta t_k$ is elapsed sample time in seconds. Both latency values use the same
unit. $I_k$ accumulates normalized error over elapsed seconds within its configured
bound, and $D_k$ filters the negative normalized latency slope. The proportional,
integral and derivative gains $K_p$, $K_i$ and $K_d$ convert those terms into a slot
change. Fractional changes accumulate before the controller selects an integer
step.

The controller clamps the integral, clears outward pressure at bounds, holds a
normalized deadband, accumulates fractional steps and limits each integer change
to `maximumStep`. Idle or unsaturated windows hold the target and clear accumulated
upward pressure. After an increase, lower observed completion rate together with
higher latency causes a rollback and two-window growth cooldown. A detected capacity
loss at a steady target starts a downward throughput search; it restores the preceding
target when a further reduction loses completed work. The learned ceiling holds
growth for ten sample windows before another bounded probe. This allows recovery
when the capacity knee shifts in either direction. CPU or memory
pressure and dependency failures take priority over optimization.

This is an online search under explicit constraints. Gains and latency objectives
are configuration inputs. The deterministic tests establish bounded adaptation,
resource backoff and queue ownership. Throughput improvement over a static pool is
a workload measurement for the deployed Windows service.

## Configure each tier

`helm/outsystems/values.yaml` owns `iis.runtime.admission` for common gains, sampling,
queue size and slot bounds. `iis.read.targetLatencyMilliseconds` and
`iis.write.targetLatencyMilliseconds` supply independent objectives. `mode: static`
holds the initial slot target; `mode: pid` enables feedback. Initial and step hints
are capped by the effective SQL share. A minimum above that share fails startup.

The same settings reach the centralized `IIS_ADMISSION_*` environment snapshot in
`RelayHandler.cs`. `IIS_MEMORY_LIMIT_BYTES`, the memory reserve, CPU millicores and
effective worker count supply resource shares. A standalone zero memory budget is
explicit in `/status`; a chart deployment supplies its limit through the downward API.

The [PID/KEDA reference profile](../helm/outsystems/references/values-pid-keda.yaml)
selects independent outer replica scaling. Choose either native HPA or KEDA with
`iisAutoscaling.mode`; each Deployment has one replica controller. KEDA retains CPU
and memory triggers and optionally accepts a user-supplied external pressure query.
The pod and database ceilings remain shared between both modes.

## Observe and verify

`/status` includes `admission`: current/minimum/maximum slots, active work, waiters,
queue capacity, rejections, adjustment count, learned search ceiling, probe wait, measured completion rate, mean service
time, resource fractions and the current control reason. `/metrics` exports the
corresponding `relay_admission_*` series with bounded process-ID labels. CLR worker
and I/O thread counts remain separately visible.

IIS web-garden requests, including a scrape, reach an individual worker. Interpret
these as observed process metrics. For complete replica-level traffic scaling,
configure KEDA's optional Prometheus trigger from an independent ingress or database
signal. ServiceMonitors select read/write Services separately; configure their labels
and the Prometheus namespace selector for your monitoring deployment.

From the repository root:

```bash
poetry run python -m scripts.check source
pwsh -NoLogo -NoProfile -File scripts/ci/Test-PowerShell.ps1
poetry run python -m scripts.check helm
```

The native suite compiles the same C# core used by IIS, exercises finite PID bounds,
overload handling, throughput rollback, FIFO ownership, cancellation and shutdown,
and verifies that failed Pester discovery returns failure. Windows CI also compiles
the ASP.NET integration and executes the disposable IIS/SQL fixture.

The [load-study guide](load-studies.md) supplies PID/static and async/threaded comparisons,
fixed-capacity trials, two-minute outer-autoscaling plateaus and the traffic-latency map.
