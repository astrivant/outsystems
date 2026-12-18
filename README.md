# OutSystems

<img src="https://raw.githubusercontent.com/astrivant/outsystems/e02d7591552ccd794af06949576c76b0955eaaf7/docs/assets/outsystems-icon.svg" alt="Airwave headphones, the OutSystems storefront project icon" width="180">

[![Python runtime line coverage](https://astrivant.github.io/outsystems/badges/coverage.svg)](https://astrivant.github.io/outsystems/badges/coverage.json)

OutSystems uses the fictional Relay Supply storefront to demonstrate read/write service placement with a small electronics
storefront. Its local preview uses browser-owned inventory; the GKE deployment sends
bounded work through separate Windows IIS services to a persistent SQL Server.
Independent node groups make each tier's capacity and bottlenecks visible.

<!-- toc:start -->
**Table of contents**

- [Quick start](#quick-start)
- [Challenge response](#challenge-response)
  - [1. Introduction to the OutSystems Platform](#1-introduction-to-the-outsystems-platform)
  - [2. Detailed recommended infrastructure](#2-detailed-recommended-infrastructure)
  - [3. Blueprint diagram](#3-blueprint-diagram)
  - [4. Recommended tuning](#4-recommended-tuning)
  - [General requirements and acceptance](#general-requirements-and-acceptance)
- [OutSystems architecture](#outsystems-architecture)
  - [Live IIS request path](#live-iis-request-path)
  - [Optional queued Python request path](#optional-queued-python-request-path)
  - [SDK, load generator, and network path](#sdk-load-generator-and-network-path)
  - [GKE node pools and workload placement](#gke-node-pools-and-workload-placement)
- [Python API client](#python-api-client)
- [Inputs and configuration](#inputs-and-configuration)
- [Operations](#operations)
- [Validation](#validation)
  - [Trivy security scanning](#trivy-security-scanning)
- [Repository layout](#repository-layout)
- [License](#license)
<!-- toc:end -->

## Quick start

Use the Node release line declared in [`package.json`](package.json) and the
committed npm lockfile. From the repository root:

```bash
npm ci
npm test
npm run dev
```

`npm run build` produces `dist/`. GitHub Pages and the Linux nginx image use
`pkg/frontend/static/runtime.json` with simulated inventory. The Windows image selects live
same-origin APIs through its own `runtime.json`. The UI displays the selected mode.

## Challenge response

The brief describes an electronics retailer serving **500,000 B2C visits/day** and
**5,000 B2B visits/day**. It asks for high availability, disaster recovery,
performance and sound operating practices, using Windows Server, IIS, SQL Server
and OutSystems 11. This design selects **Google Cloud**. Relay Supply supplies the
small, executable storefront used to test the application and infrastructure boundaries.

| Channel | Daily visits | Average visits/second | Average seconds between visits | Capacity implication |
| --- | ---: | ---: | ---: | --- |
| B2C shoppers | 500,000 | 5.79 | 0.173 | Catalog browsing, campaign peaks and inventory-consuming orders |
| B2B retailers | 5,000 | 0.058 | 17.28 | Partner API calls, larger batches, durable retry identities and separate quotas |

Visits and backend requests have different units. For daily visits $V$, measured
backend calls per visit $r$, and peak-to-average factor $p$, size the offered rate as
$\lambda_{\mathrm{peak}}=(V/86400)rp$. Measure those inputs and partner batch sizes
before choosing machine shapes. The bundled `mixed-1000` profile is a **1,000
logical units/s test workload**; receipt polling and retries add HTTP attempts.

### 1. Introduction to the OutSystems Platform

OutSystems 11 is a low-code application platform: [Service Studio](https://success.outsystems.com/documentation/11/getting_started/service_studio_overview/) defines apps,
[Platform Server](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/possible_setups_for_an_outsystems_infrastructure/infrastructure_architecture_and_deployment_options/) builds and deploys them, [Service Center](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/configure_your_outsystems_environment/) operates each environment,
and [LifeTime](https://success.outsystems.com/documentation/11/managing_outsystems_platform_and_application_lifecycle/) coordinates applications and releases across environments. The
[installation guide](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/)
places Platform Server in each application environment and LifeTime in its own
management environment. Separate development, quality and production release paths
preserve that ownership.

For the licensed platform, use vendor-supported Windows/IIS hosts and SQL Server
versions and editions. The [current system requirements](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/outsystems_11_system_requirements/)
include Windows Server 2022, IIS 10 and SQL Server 2022; check the selected Platform
Server release's database compatibility level. SQL Server Express in the hosted
fixture serves disposable tests; a licensed deployment selects a supported edition.

This repository implements handwritten IIS APIs and companion services to exercise
the storefront, routing, SQL, scaling and recovery behavior. Licensed Platform
Server installation, application publication and LifeTime integration form the
separate vendor-platform rollout.

### 2. Detailed recommended infrastructure

For licensed O11, place Windows/IIS front ends on private GCP VMs behind HTTPS load
balancing. Give B2C and B2B separate frontend groups and deployment zones, with at
least two healthy serving instances per tier across availability zones. Keep
management endpoints private. LifeTime owns its dedicated environment; each
application environment has its deployment-controller role and recovery procedure.
Vendor [environment and deployment-zone guidance](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/possible_setups_for_an_outsystems_infrastructure/)
explains how modules, frontend farms and zone addresses fit together.

Give partner integrations their own machine identity, request and batch quotas,
and explicit retry contracts. The [API contract](docs/api.md) and
[Python client](pkg/outsystems-client/README.md) exercise catalog reads, orders,
stock corrections and durable UUID receipts; partner identity integration belongs
to the production boundary.

Use licensed Windows SQL Server VMs: one write primary and a quorum-managed
synchronous secondary for zonal failover, plus an independently recoverable regional copy. Plan SQL edition,
replication, failover authority and recovery drills together. Treat readable
application replicas as a separately configured integration contract. Keep the
platform's database routing aligned with its supported configuration.

The executable GKE reference below studies the corresponding service boundaries:
regional control plane, Windows/IIS workers, independently bounded SQL reader and
writer pools, and optional Linux Kafka consumers and cached reads. Cloud owns the
foundation; the Terraform roots here own the workload. Windows and database
capacity use on-demand placement; elastic Linux companions can use the declared
spot-capacity options while preserving their availability floor.

### 3. Blueprint diagram

- [O11 production versus Relay GKE evidence](#o11-production-versus-relay-gke-evidence)
- [O11 release control](#o11-release-control)
- [O11 high availability and disaster recovery](#o11-high-availability-and-disaster-recovery)

#### O11 production versus Relay GKE evidence

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    subgraph O11["Recommended: licensed OutSystems 11 on private Compute Engine VMs"]
        OEdge["HTTPS load balancer"] --> OFarm["B2C and B2B Windows / IIS frontend farms"]
        OFarm --> ODb["Licensed SQL Server with zonal HA"]
        ORelease["LifeTime and Deployment Controller"] -.-> OFarm
    end
    subgraph Relay["Implemented reference: Relay Supply on GKE"]
        REdge["External HTTPS Gateway"] --> RFarm["Handwritten Windows / IIS read and write APIs"]
        RFarm --> RDb["SQL Server fixture: one writer"]
        REdge --> RQueue["Optional Linux read cache and queued writes"]
        RQueue --> RDb
    end
```

Relay exercises routing, read/write isolation and durable order receipts.
Its [hosted IIS/SQL acceptance test](tests/e2e/iis/README.md) does not install,
publish to or fail over licensed O11. Browse the implemented
[Terraform cluster root](terraform/projects/outsystems/cluster),
[Helm chart](helm/outsystems/README.md) and
[delivery acceptance](docs/delivery.md) for code and rollout status.

#### O11 release control

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    Life["LifeTime: dedicated management environment"]
    Life -->|"Promote through Dev and QA to approved production release"| Control["Production Deployment Controller: one active role"]
    Control -->|"Compile and deploy B2C modules"| Retail["B2C deployment zone: private Windows / IIS app farm"]
    Control -->|"Compile and deploy B2B modules"| Trade["B2B deployment zone: private Windows / IIS app farm"]
    Edge["Public HTTPS load balancer"] -->|"Shopper route"| Retail
    Edge -->|"Authenticated partner route"| Trade
```

Solid arrows show direction, not a shared ingress path. LifeTime coordinates releases;
each target environment has its own Deployment Controller. An O11 deployment zone
selects the frontends that receive a module; a GCP availability zone is a physical
failure domain. Spread each IIS farm across at least two availability zones and
point each deployment-zone address to the correct farm. Keep release control off the
public request path. See [O11 architecture and server roles](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/setting_up_outsystems/possible_setups_for_an_outsystems_infrastructure/infrastructure_architecture_and_deployment_options/)
and [deployment-zone routing](https://success.outsystems.com/documentation/11/deploying_apps/selective_deployment_using_deployment_zones/recommended_network_architecture/).

#### O11 high availability and disaster recovery

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart TB
    subgraph Primary["Primary region: two or more availability zones"]
        LB["HTTPS load balancer: health checks and drain"] --> A["Zone A: B2C and B2B IIS frontends"]
        LB --> B["Zone B: B2C and B2B IIS frontends"]
        A --> Listener["Supported SQL listener / endpoint"]
        B --> Listener
        Listener --> SQLA["SQL writer - zone A"]
        Listener -.->|"After authorized failover"| SQLB["SQL synchronous secondary - zone B"]
        SQLA -->|"Synchronous replication; quorum governs promotion"| SQLB
        Ctrl["Active Deployment Controller"] -.->|"Manual recovery and validation"| CtrlR["Recovery host: controller role inactive"]
    end
    subgraph Recovery["Separate recovery region"]
        Vault["Cloud Storage: verified full and log backups"]
        Target["Restore SQL and O11 environment; validate app traffic"]
        Cutover["Authorize traffic cutover"]
        Vault --> Target --> Cutover
    end
    SQLA -->|"Export full and transaction-log backups"| Vault
    Ctrl -.->|"Preserve platform release and configuration recovery inputs"| Target
```

The load balancer can keep traffic on healthy frontends; a controller outage can block
new publishing without taking healthy frontends out of service. The controller is
not an active-active tier: use the [OutSystems manual recovery procedure](https://success.outsystems.com/documentation/11/setup_outsystems_infrastructure_and_platform/designing_outsystems_infrastructures/disaster_recovery_and_high_availability_for_outsystems_platform_servers/).
Implement the SQL topology only after checking edition, listener compatibility and
quorum; [Google's SQL Server on Compute Engine design](https://docs.cloud.google.com/architecture/sql-server-alwayson-availability-group-compute-engine)
covers zonal HA and off-region backup choices. Regional recovery is not automatic:
set the backup cadence to meet RPO, then measure restore, application validation
and traffic cutover against RTO. The [Relay recovery runbook](docs/database-recovery.md)
exercises SQL backup and restore mechanics only.

### 4. Recommended tuning

| Boundary | Tuning and evidence |
| --- | --- |
| IIS execution | Size web-garden processes from effective CPU and memory. The inner PID adjusts admitted business-request slots; the CLR owns its thread pool. Compare `pid` and `static` under the same workload. |
| SQL connections | Divide the pod connection budget among workers and retain headroom for backup and operations. Bound total connections at maximum replicas plus rollout surge. |
| Horizontal scaling | Give each Deployment one outer controller, HPA or KEDA. Scale IIS reads, IIS writes and consumers from their own pressure signals; retain minimum ready capacity and stabilization windows. |
| Database work | Inspect query plans, index use, lock waits, commit latency and storage IOPS. Preserve parameterized queries, atomic stock updates and UUID-based durable receipts. |
| Cache and queue | Measure hit ratio, invalidation lag, queue lag and durable completion. Bound consumer concurrency by SQL capacity and apply backpressure before the writer saturates. |
| Network and timeouts | Keep callers near their data, use pooled connections, explicit timeouts and bounded retries. Separate partner quotas and batch admission from shopper traffic. |
| Measurement | Track completed units/s, HTTP attempts/s, p50/p95/p99, rejection, shedding, CPU, memory, disk and network. Run fixed-capacity strong/weak tests separately from elastic ramp, cycle and recovery tests. |

[PID and connection controls](docs/adaptive-concurrency.md),
[load profiles and Grafana views](docs/load-studies.md), and
[chart reference configurations](helm/outsystems/references/README.md) provide the
exact settings and commands. A capacity knee is where extra offered load yields
little additional completed throughput while latency or rejected work increases.
Use that measured point to set admission and scaling targets.

### General requirements and acceptance

| Requirement | How the design addresses it | Evidence and production acceptance |
| --- | --- | --- |
| High availability | Redundant serving tiers, regional control plane, separate service pools and readiness-driven routing. | Chart properties and placement checks cover declared bounds. SQL replication, quorum and failover require configured replicas and a witnessed drill; the executable SQL fixture owns one writer. |
| Disaster recovery | A full baseline followed by SQL transaction-log increments, separate archive storage and explicit restore admission. | [Recovery tests and runbook](docs/database-recovery.md) verify checksums, LSN continuity and committed data. The default six-hour schedule gives backup cadence; select frequency from the required RPO and measure restore/cutover time for RTO. Choose archive placement and a recovery target that survive the intended regional failure. |
| Performance | Separate read/write pools, bounded PID admission, optional cached reads and queued writes. | [Matched load studies](docs/load-studies.md) define throughput, latency, loss and observed resource-capacity coordinates. Tune from peak traffic and measured bottlenecks. |
| Best practices | Private management paths, scoped SQL roles and Workload Identity, external credential references, pinned dependencies, health checks and bounded shutdown. | Source tests, real IIS/SQL acceptance, Terraform mock plans, Helm properties and Trivy gates run in CI. Production admission also checks vendor installation, live network paths, failover and workload SLOs. |

Recovery point objective (RPO) describes acceptable data loss; recovery time
objective (RTO) describes acceptable service restoration time. Record those business
targets first. Backup age, job duration and upload delay determine recoverable lag;
a successful six-hour schedule alone provides the cadence. A drill measures archive
download, database restore, application validation and traffic cutover together.

## OutSystems architecture

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    browser[Browser or bounded load] --> edge[Public HTTPS Gateway]
    edge --> read[Windows IIS read tier]
    edge --> write[Windows IIS write tier]
    read --> primary[Persistent SQL writer]
    write --> primary
    read -. configured readable replica .-> replica[Optional SQL reader]
    cloud[Cloud foundation] --> network[Shared VPC / separate generator NAT]
    network --> cluster[OutSystems-owned regional GKE]
    click browser href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/load/job.yaml#L3-L21" "Load Job" _blank
    click edge href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/gateway/gateway.yaml#L3-L21" "Gateway listener" _blank
    click read href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L3-L15" "Read/write Deployment template" _blank
    click write href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L30-L49" "Windows placement and role" _blank
    click primary href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/sql/statefulset.yaml#L3-L13" "Single-writer StatefulSet" _blank
    click replica href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L46-L49" "IIS selection of configured reader" _blank
    click cloud href "https://github.com/astrivant/outsystems/blob/main/terraform/projects/outsystems/cluster/main.tf#L1-L15" "Foundation inputs at the Terraform boundary" _blank
    click network href "https://github.com/astrivant/outsystems/blob/main/terraform/modules/cluster/main.tf#L115-L119" "Workload vs. generator subnet assignment" _blank
    click cluster href "https://github.com/astrivant/outsystems/blob/main/terraform/modules/cluster/main.tf#L12-L42" "Regional GKE resource" _blank
```

Click a node where Mermaid links are supported, or use these direct source links
when your renderer disables diagram interactions. These links describe the GKE
reference, not declarations for the licensed O11 blueprint above.

| Diagram node | Declaration | Related source or ownership |
| --- | --- | --- |
| Browser or bounded load | [Load Job](helm/outsystems/templates/load/job.yaml#L3-L21) | [Preview runtime](pkg/frontend/static/runtime.json#L1-L3) |
| Public HTTPS Gateway | [Gateway listener](helm/outsystems/templates/gateway/gateway.yaml#L3-L21) | [HTTPRoute rules and backends](helm/outsystems/templates/gateway/httproute.yaml#L3-L13) |
| Windows IIS read tier | [Read/write Deployment template](helm/outsystems/templates/iis/deployment.yaml#L3-L15) | [Reader values](helm/outsystems/values.yaml#L50-L66) |
| Windows IIS write tier | [Windows placement and role](helm/outsystems/templates/iis/deployment.yaml#L30-L49) | [Writer values](helm/outsystems/values.yaml#L50-L66) |
| Persistent SQL writer | [Single-writer StatefulSet](helm/outsystems/templates/sql/statefulset.yaml#L3-L13) | [Persistent volume declaration](helm/outsystems/templates/sql/statefulset.yaml#L73-L82) |
| Optional SQL reader | [IIS selection of configured reader](helm/outsystems/templates/iis/deployment.yaml#L46-L49) | [Optional reader pool](terraform/modules/cluster/main.tf#L3-L9); replication is configured separately |
| Cloud foundation | [Foundation inputs at the Terraform boundary](terraform/projects/outsystems/cluster/main.tf#L1-L15) | Project, Shared VPC and NAT are owned upstream; this repo consumes them |
| Shared VPC / separate generator NAT | [Workload vs. generator subnet assignment](terraform/modules/cluster/main.tf#L115-L119) | [Foundation network contract](terraform/README.md#foundation-network-contract) |
| OutSystems-owned regional GKE | [Regional GKE resource](terraform/modules/cluster/main.tf#L12-L42) | [Independent role pools](terraform/modules/cluster/main.tf#L92-L108) |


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

The diagrams below link to declarations where Mermaid links are supported. Use the plain source links when a renderer disables interactions. The node-placement inventory opens as an SVG.

### Live IIS request path

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    Browser["Browser"] -->|"HTTPS"| Route["Gateway / HTTPRoute"]
    subgraph Serving["GKE · workload subnet"]
        Read["Windows IIS · storefront and reads"]
        Write["Windows IIS · writes"]
        Primary["SQL Server · primary"]
        Reader["SQL Server · optional reader"]
    end
    Route -->|"Assets and reads"| Read
    Route -->|"Orders and stock writes"| Write
    Read -->|"Default"| Primary
    Write --> Primary
    Read -.->|"If configured and ready"| Reader
    click Browser href "https://github.com/astrivant/outsystems/blob/main/pkg/frontend/vite.config.mjs#L1-L15" "Open vite.config.mjs" _blank
    click Route href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/gateway/httproute.yaml#L8-L78" "Open httproute.yaml" _blank
    click Read href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L30-L49" "Open deployment.yaml" _blank
    click Write href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L30-L49" "Open deployment.yaml" _blank
    click Primary href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/sql/statefulset.yaml#L3-L13" "Open statefulset.yaml" _blank
    click Reader href "https://github.com/astrivant/outsystems/blob/main/terraform/modules/cluster/main.tf#L3-L9" "Open main.tf" _blank
```

The browser uses the same public HTTPS origin for storefront assets and APIs. In direct mode, the Gateway sends reads to Windows IIS read pods and writes to Windows IIS write pods. Both use the SQL primary by default; IIS reads can use an independently configured readable replica.

[Gateway and route](helm/outsystems/templates/gateway/httproute.yaml#L8-L48) · [Windows IIS placement and SQL routing](helm/outsystems/templates/iis/deployment.yaml#L30-L49) · [SQL writer StatefulSet](helm/outsystems/templates/sql/statefulset.yaml#L3-L13)

### Optional queued Python request path

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    Browser["Browser"] -->|"HTTPS"| Route["Gateway / HTTPRoute"]
    Route -->|"Static assets"| IIS["Windows IIS"]
    Route -->|"Catalog and receipts"| Read["Python · read API"]
    Route -->|"Submit writes"| Write["Python · write admission"]
    Read -->|"Catalog cache"| Cache["Dragonfly"]
    Read -->|"Cache miss or receipt lookup"| SQL["SQL Server"]
    Write -->|"Enqueue"| Kafka["Kafka"]
    Kafka --> Collector["Python · collector"]
    Collector -->|"Commit transaction"| SQL
    Collector -.->|"Acknowledge after commit"| Kafka
    click Browser href "https://github.com/astrivant/outsystems/blob/main/pkg/frontend/vite.config.mjs#L1-L15" "Open vite.config.mjs" _blank
    click Route href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/gateway/httproute.yaml#L46-L78" "Open httproute.yaml" _blank
    click IIS href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L30-L49" "Open deployment.yaml" _blank
    click Read href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/queued/deployment.yaml#L3-L36" "Open deployment.yaml" _blank
    click Write href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/queued/deployment.yaml#L3-L36" "Open deployment.yaml" _blank
    click Cache href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/queued/deployment.yaml#L87-L94" "Open deployment.yaml" _blank
    click SQL href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/sql/statefulset.yaml#L3-L13" "Open statefulset.yaml" _blank
    click Kafka href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/queued/deployment.yaml#L63-L73" "Open deployment.yaml" _blank
    click Collector href "https://github.com/astrivant/outsystems/blob/main/docs/api.md#L28-L40" "Open api.md" _blank
```

Static assets still come from IIS. With queued traffic enabled, the Gateway sends business reads and receipt lookups to the Linux read API, with Dragonfly for catalog reads and SQL on cache misses. Write admission sends work to Kafka; the collector commits the SQL transaction before acknowledging the Kafka offset.

[Gateway read and write routes](helm/outsystems/templates/gateway/httproute.yaml#L46-L78) · [Queued Deployments](helm/outsystems/templates/queued/deployment.yaml#L1-L36) · [Commit and acknowledgment contract](docs/api.md#L28-L40)

### SDK, load generator, and network path

```mermaid
---
config:
  theme: base
  themeVariables:
    darkMode: false
    background: "#EAF8F7"
    primaryColor: "#D3E3F1"
    primaryTextColor: "#15384A"
    primaryBorderColor: "#537B91"
    secondaryColor: "#D3E3F1"
    secondaryTextColor: "#15384A"
    tertiaryColor: "#EAF8F7"
    tertiaryTextColor: "#15384A"
    clusterBkg: "#EAF8F7"
    clusterBorder: "#94B8BA"
    lineColor: "#4D6D7C"
    textColor: "#15384A"
    edgeLabelBackground: "#EAF8F7"
---
flowchart LR
    Local["External caller · Python SDK"] -->|"DNS and HTTPS"| Edge["Public HTTPS · GKE Gateway"]
    subgraph Generator["Dedicated generator subnet"]
        Load["Linux load pool · SDK Job"] --> NAT["Generator NAT"]
    end
    NAT -->|"Public HTTPS"| Edge
    subgraph Workload["Private workload subnet"]
        IIS["Windows IIS"]
        Python["Queued Python APIs · optional"]
        DB["SQL Server"]
        Queue["Kafka and Dragonfly"]
    end
    Edge -->|"Default routes"| IIS
    Edge -->|"Queued routes if enabled"| Python
    IIS --> DB
    Python --> DB
    Python --> Queue
    click Local href "https://github.com/astrivant/outsystems/blob/main/pkg/outsystems-client/README.md#traffic-for-load-tests" "Open README.md" _blank
    click Edge href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/gateway/gateway.yaml#L10-L21" "Open gateway.yaml" _blank
    click Load href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/load/job.yaml#L3-L21" "Open job.yaml" _blank
    click NAT href "https://github.com/astrivant/outsystems/blob/main/terraform/README.md#foundation-network-contract" "Open README.md" _blank
    click IIS href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/iis/deployment.yaml#L30-L49" "Open deployment.yaml" _blank
    click Python href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/gateway/httproute.yaml#L46-L78" "Open httproute.yaml" _blank
    click DB href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/templates/sql/statefulset.yaml#L3-L13" "Open statefulset.yaml" _blank
    click Queue href "https://github.com/astrivant/outsystems/blob/main/helm/outsystems/references/values-queued.yaml" "Open values-queued.yaml" _blank
```

The SDK can run on a laptop or in a Linux load Job. In-cluster load runs on the dedicated generator subnet and exits through its NAT to the external HTTPS hostname, then enters through the public GKE Gateway and HTTPRoute into the workload subnet. IIS or the queued services reach private dependencies; the SDK never connects directly to SQL.

[SDK load guide](pkg/outsystems-client/README.md#traffic-for-load-tests) · [Load Job](helm/outsystems/templates/load/job.yaml#L3-L21) · [Generator subnet assignment](terraform/modules/cluster/main.tf#L115-L119) · [HTTPS listener](helm/outsystems/templates/gateway/gateway.yaml#L10-L21)

### GKE node pools and workload placement

[![GKE node pools and workload placement. Click to open the full-size diagram.](docs/architecture/node-placement.png)](docs/architecture/node-placement.svg)

Terraform defines Linux default and core on-demand pools, paired observability pools, and separate on-demand Windows IIS read and write pools. SQL uses one selected OS, with an optional reader pool. Linux `sql-services` and `load` each have Spot and on-demand pools in the same class; the Helm placement helper matches OS and class, not Spot-first preference. Load alone uses the separate generator subnet.

[Pool catalog](terraform/modules/cluster/files/pools.json#L1-L16) · [Figure source](scripts/documentation/plot-node-placement.py) · [SQL OS and reader admission](terraform/modules/cluster/main.tf#L3-L9) · [Node-pool resource and subnet](terraform/modules/cluster/main.tf#L92-L119) · [Helm placement labels and tolerations](helm/outsystems/templates/_helpers.tpl#L1-L16)

## Python API client

With Python 3.14 or 3.15, install the standalone library from this checkout:

```bash
python -m pip install ./pkg/outsystems-client
```

Set `OUTSYSTEMS_BASE_URL` to your deployment, then use `Client.from_env()` or
`AsyncClient.from_env()` to read inventory, place orders and correct stock. The
[client guide](pkg/outsystems-client/README.md) covers durable completion, retry
identities, split read/write endpoints and the thread/async load-test adapters.
Python services also expose `/openapi.json` on their operational boundary. The
[HTTP contract guide](docs/api.md#versioned-http-contract) links packaged schemas,
regeneration commands and route/request/response parity tests.

## Inputs and configuration

The browser preview starts with the committed synthetic runtime configuration.
Remote services receive validated settings through Helm values and protected
Secrets. Environment inputs are read once by the owning runtime configuration.

| Input group | Purpose and scope | Source and requiredness |
| --- | --- | --- |
| Frontend `runtime.json` | Select simulated inventory or same-origin IIS APIs | Browser preview includes its fixture; IIS generates live configuration |
| `SQL_SERVER`, `SQL_PASSWORD` | Connect the selected runtime role to SQL | Required for database work; role-specific Secret references |
| `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_SSL_*` | Admit queued work and consume durable events | Required by queued services; TLS settings and protected material |
| `CACHE_*` | Select the read cache and short expiry | Queued read service; defaults and validation are in the configuration guide |
| `IIS_*`, `SQL_POD_CONNECTION_LIMIT` | Bound listeners, worker processes and PID admission | Helm values, downward API and explicit standalone overrides |
| `OUTSYSTEMS_BACKUP_*` | Select archive storage, limits and restore workspace | Recovery Jobs and their least-privilege runtime identity |
| `OUTSYSTEMS_BASE_URL`, `OUTSYSTEMS_LOAD_*` | Select client targets and admit synthetic writes | Explicit client/load configuration; write profiles require opt-in |
| `GKE_LAB_CONFIGURATION` | Supply deployment and registry bindings | Protected CI environment after foundation delivery |

The [configuration guide](docs/configuration.md) defines defaults, precedence,
validation and custody. [Categorical Helm references](helm/outsystems/references/README.md)
provide small configuration slices with generated parameter tables.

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
registry. Its protected environment receives `GKE_LAB_CONFIGURATION` through
Cloud's [configuration delivery procedure](docs/delivery.md#remote-rollout-preparation)
after the foundation has been deployed.
Release signing, remote permission tests and the paid deployment gate are part
of the delivery acceptance described in the linked guide.

## Validation

Infrastructure tooling supports Python 3.14 and 3.15. [`pyproject.toml`](pyproject.toml)
and [`poetry.lock`](poetry.lock) own Python dependencies; [`package.json`](package.json)
and its lockfile own Node tooling. Native version pins live in
[`.config/native-tools.json`](.config/native-tools.json), the Terraform roots and
CI setup. [`Brewfile`](Brewfile) lists macOS contributor tools. Install the locked
development group and repository-local Terraform from this checkout. On macOS,
Homebrew supplies the native prerequisites; Python 3.14 or 3.15 is required.

```bash
brew bundle install --file=Brewfile
npm ci
poetry sync
poetry run python -m scripts.tools --install-terraform
export PATH="$PWD/.cache/tools/bin:$PATH"
CHECKPOINT_DISABLE=1 terraform version
poetry run pre-commit install --hook-type pre-commit --hook-type pre-push
poetry run pre-commit run --all-files
```

The maintained installer verifies its downloaded release and the selected CLI
version. Its binaries, recent-version metadata and configuration home stay inside
`.cache/tools/`. See [native setup](docs/configuration.md#contributor-tooling) for
the input pins and Linux prerequisites.

The check CLI streams child output and writes bounded INFO diagnostics to stderr.
Use `poetry run python -m scripts.check helm --debug` for an individual stage;
`source`, `terraform` and `docs` select the other boundaries. The Terraform gate
runs pinned TFLint language rules, locked-provider validation and synthetic mock
plans. Source checks use fixture inputs and preserve remote deployment admission.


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

### Trivy security scanning

The independent source job scans locked dependencies. The nginx, API, backup and
load image jobs scan their built Linux production images. Manual release jobs
build with `--target production`, scan that local Linux image, then tag and push
the same image after registry authentication. Windows/IIS keeps its native service
acceptance and Windows servicing requirements.

The [shared scanner action](.github/actions/trivy/action.yml) pins the scanner and
upstream actions. It retains all severities and findings awaiting fixes for seven
days, then fails CI for fixable HIGH or CRITICAL vulnerabilities. Scanner errors
also fail the job. Python production images retain application dependencies and
exclude package installers and their bootstrap wheels. This complements the existing universal Python-lock and npm
audits. The [scan configuration](.config/trivy.yaml) excludes generated build and
tool directories; image scans cover their packaged runtime dependencies.

On macOS with Homebrew, install and check native tools from the repository root.
Match `trivy --version` to the scanner pin in the shared action when replaying a CI
result, then run the source gate:

```bash
brew bundle install --file=Brewfile
brew bundle check --file=Brewfile
trivy --version
mkdir -p .cache/security
trivy fs --config .config/trivy.yaml --scanners vuln \
  --format json --output .cache/security/source.json .
trivy fs --config .config/trivy.yaml --scanners vuln \
  --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 .
```

## Repository layout

Agent onboarding starts at [`SKILL.md`](SKILL.md). Builds, checks and deployment commands require this source checkout.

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
