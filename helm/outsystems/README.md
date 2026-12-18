# OutSystems chart

<!-- toc:start -->
**Table of contents**

- [Project and license](#project-and-license)
- [Template layout](#template-layout)
- [Configure](#configure)
- [Credentials and public routing](#credentials-and-public-routing)
- [Traffic isolation](#traffic-isolation)
- [Database archives](#database-archives)
- [Validate](#validate)
- [Parameters](#parameters)
  - [Application lifecycle](#application-lifecycle)
  - [Namespace ownership](#namespace-ownership)
  - [IIS role services](#iis-role-services)
  - [SQL data ownership](#sql-data-ownership)
  - [Runtime credential synchronization](#runtime-credential-synchronization)
  - [Public HTTPS boundary](#public-https-boundary)
  - [Controller release switches](#controller-release-switches)
  - [Namespace traffic boundaries](#namespace-traffic-boundaries)
  - [Scheduled database recovery archives](#scheduled-database-recovery-archives)
  - [IIS custom-resource autoscaling](#iis-custom-resource-autoscaling)
  - [Observability resources](#observability-resources)
  - [Sealed bootstrap references](#sealed-bootstrap-references)
  - [Manual load studies](#manual-load-studies)
  - [Scaling and traffic dashboards](#scaling-and-traffic-dashboards)
  - [Queued API and collector services](#queued-api-and-collector-services)
  - [Optional queued backing services](#optional-queued-backing-services)
  - [Queued backing controller switches](#queued-backing-controller-switches)
<!-- toc:end -->

The chart separates Windows IIS read/write Deployments and HPAs from one persistent
Linux SQL writer. Parent values enable pinned upstream KEDA, ESO, Sealed Secrets
and monitoring dependencies independently. Install controllers and their CRDs
before enabling namespaced runtime resources.

## Project and license

The [public source](https://github.com/astrivant/outsystems) owns this chart.
Its [Apache 2.0 license](LICENSE) and [attribution notice](NOTICE) ship in the chart
archive; upstream dependency notices remain beside their distributions.

## Template layout

Resource templates are grouped by component: `iis/`, `sql/`, `gateway/`,
`secrets/`, `network/` and `backups/`. Each file renders one Kubernetes resource
kind. IIS Deployment, Service and HorizontalPodAutoscaler templates retain their
read/write iteration. Network policies have separate files for each traffic
boundary. Shared helpers validate chart inputs before resource bodies run.

## Configure

`values.yaml` documents each owned input. Set `workloads.enabled` only with a
published Windows image digest and existing namespaces. `sql.enabled` additionally
requires explicit EULA acceptance, the reviewed SQL digest and a runtime Secret.
A one-shot `sql.bootstrap` Job initializes synthetic tables and least-privilege
read/write logins; repeat execution preserves existing inventory and orders.

`iis.read` and `iis.write` own separate replica ceilings and role placement.
Their combined ceilings, both rollout surges and the SQL connection reserve must
fit `sql.connectionBudget`. The chart rejects an overcommitted configuration.
The SQL engine stays at one writer; its node pool scales independently of the IIS
tiers and an optional separately configured readable replica.

## Credentials and public routing

ESO uses namespaced 1Password SDK stores. Supply bootstrap token Secrets out of
band in the IIS and SQL namespaces. The dedicated vault supplies administrator,
read-only and writer passwords. The IIS runtime receives only role credentials;
the bootstrap Job alone receives the administrator password. Use separate owners
and names for bootstrap and synchronized Secrets.

The optional GKE Gateway references an existing static address, certificate map
and Cloud Armor policy. Its route allowlist covers the storefront, static assets
and the two API paths. Health, metrics and direct SQL listeners remain private.

## Traffic isolation

IIS, SQL and the generator namespace default to denied ingress and egress. Policies
admit cluster DNS, the reviewed Gateway source ranges, private monitoring, and the
role-specific SQL path. The SQL initialization Job has its own database-only rule.
Generator HTTP egress requires the approved public VIP on TCP 443. Node transport
to the Kubernetes control plane stays separate from workload traffic.

The cluster enables GKE Dataplane V2. Confirm Windows policy enforcement, DNS,
Service DNAT and rejected direct Pod/SQL requests during live acceptance. Supply
node-local DNS CIDRs explicitly when that optional cluster feature is enabled.

## Database archives

`backups.enabled` defaults to true for the managed SQL writer, with a configurable
six-hour UTC CronJob. Supply its immutable image and Terraform-created bucket and
Workload Identity references. The shared staging PVC preserves native backup
files across upload retries. The separate [restore chart](../outsystems-restore/README.md)
requires an explicitly confirmed, quiesced target. See [recovery operations](../../docs/database-recovery.md).

## Validate

```bash
helm dependency build helm/outsystems
helm lint helm/outsystems
```

CRD lifecycle, schema registration and property checks are required rollout
acceptance work described in [the delivery guide](../../docs/delivery.md).

## Parameters

### Application lifecycle

| Name                | Description                                                    | Value   |
| ------------------- | -------------------------------------------------------------- | ------- |
| `workloads.enabled` | Render workload resources after controllers and CRDs are ready | `false` |

### Namespace ownership

| Name                          | Description                                                             | Value   |
| ----------------------------- | ----------------------------------------------------------------------- | ------- |
| `namespaces.create`           | Create retained application namespaces through the selected Helm owner  | `true`  |
| `namespaces.includeGenerator` | Include the configured load namespace before manually running load Jobs | `false` |
| `namespaces.iis`              | Windows frontend and API namespace                                      | `""`    |
| `namespaces.sql`              | Persistent SQL and runtime secret namespace                             | `""`    |

### IIS role services

| Name                                    | Description                                                                                                | Value  |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------------- | ------ |
| `iis.image`                             | Immutable private Windows image reference including @sha256                                                | `""`   |
| `iis.bindAddress`                       | Literal bind address or * for all pod interfaces                                                           | `""`   |
| `iis.port`                              | IIS container listener port                                                                                | `80`   |
| `iis.read.replicas`                     | Initial read replicas                                                                                      | `1`    |
| `iis.read.targetLatencyMilliseconds`    | PID mean admitted read-latency objective in milliseconds                                                   | `250`  |
| `iis.read.maxReplicas`                  | Read-only HPA ceiling                                                                                      | `2`    |
| `iis.write.replicas`                    | Initial write replicas                                                                                     | `1`    |
| `iis.write.targetLatencyMilliseconds`   | PID mean admitted write-latency objective in milliseconds                                                  | `500`  |
| `iis.write.maxReplicas`                 | Write-only HPA ceiling                                                                                     | `2`    |
| `iis.runtime.workerProcesses`           | auto derives the worker ceiling from CPU, memory and SQL budgets; a quoted integer selects a fixed ceiling | `""`   |
| `iis.runtime.maxWorkerProcesses`        | Absolute IIS worker-process ceiling                                                                        | `64`   |
| `iis.runtime.minimumWorkerMemoryMiB`    | Minimum private-memory allocation used when selecting a process count                                      | `256`  |
| `iis.runtime.memoryReservePercent`      | Pod memory percentage retained outside worker private-memory watermarks                                    | `25`   |
| `iis.runtime.admission.mode`            | pid adjusts application request slots; static holds the configured initial slots                           | `""`   |
| `iis.runtime.admission.minimum`         | Minimum request slots per worker, within its SQL share                                                     | `1`    |
| `iis.runtime.admission.initial`         | Initial request-slot hint capped by the worker SQL share                                                   | `2`    |
| `iis.runtime.admission.maximumStep`     | Maximum slot change per feedback window, capped by the SQL share                                           | `1`    |
| `iis.runtime.admission.queueLimit`      | Maximum owned FIFO waiters per worker                                                                      | `128`  |
| `iis.runtime.admission.intervalSeconds` | Minimum feedback sample interval                                                                           | `1`    |
| `iis.runtime.admission.kp`              | Proportional gain on normalized mean-latency error                                                         | `0.8`  |
| `iis.runtime.admission.ki`              | Integral gain per second with anti-windup                                                                  | `0.2`  |
| `iis.runtime.admission.kd`              | Filtered measurement-derivative gain                                                                       | `0.05` |
| `iis.runtime.admission.deadband`        | Normalized latency-error range held steady                                                                 | `0.05` |
| `iis.runtime.admission.cpuCeiling`      | Effective CPU-share fraction triggering conservative backoff                                               | `0.9`  |
| `iis.runtime.admission.memoryCeiling`   | Private-memory-share fraction triggering conservative backoff                                              | `0.9`  |
| `iis.resources`                         | Per-pod requests and limits                                                                                | `{}`   |
| `iis.cpuPercent`                        | CPU utilization target                                                                                     | `65`   |
| `iis.memoryPercent`                     | Memory utilization target                                                                                  | `75`   |
| `iis.connectionPool`                    | Total SQL connection budget shared across the pod worker processes                                         | `8`    |
| `iis.sqlSecret`                         | Existing per-role runtime credentials in the IIS namespace                                                 | `""`   |
| `iis.readServer`                        | Read-only SQL endpoint; empty uses the single writer                                                       | `""`   |
| `iis.surge`                             | Maximum rollout surge per tier                                                                             | `1`    |

### SQL data ownership

| Name                      | Description                                                  | Value   |
| ------------------------- | ------------------------------------------------------------ | ------- |
| `sql.enabled`             | Install the persistent single-writer SQL service             | `false` |
| `sql.image`               | Immutable Linux x86-64 SQL Server image including @sha256    | `""`    |
| `sql.credentialsSecret`   | Existing ESO-owned Secret containing sa-password             | `""`    |
| `sql.acceptEula`          | Explicit operator acceptance of Microsoft's SQL Server EULA  | `false` |
| `sql.connectionBudget`    | Reviewed database connection ceiling                         | `80`    |
| `sql.reservedConnections` | Administration and worker connection reserve                 | `16`    |
| `sql.storageClass`        | Regional or zonally compatible CSI StorageClass              | `""`    |
| `sql.storage`             | Persistent writer disk size                                  | `""`    |
| `sql.bootstrap`           | Run the bounded synthetic schema and role initialization Job | `false` |
| `sql.resources`           | Single-writer requests and limits                            | `{}`    |

### Runtime credential synchronization

| Name                       | Description                                                              | Value   |
| -------------------------- | ------------------------------------------------------------------------ | ------- |
| `secrets.enabled`          | Render namespaced ESO runtime references                                 | `false` |
| `secrets.vault`            | Dedicated demo vault identifier supplied through protected configuration | `""`    |
| `secrets.bootstrapSecret`  | Out-of-band bootstrap token Secret                                       | `""`    |
| `secrets.targetSecret`     | ESO runtime target; separate from the bootstrap Secret                   | `""`    |
| `secrets.readPasswordRef`  | Vault item/field for the read-only SQL login                             | `""`    |
| `secrets.writePasswordRef` | Vault item/field for the write SQL login                                 | `""`    |
| `secrets.sqlPasswordRef`   | Vault item/field reference for the SQL password                          | `""`    |

### Public HTTPS boundary

| Name                     | Description                                                        | Value   |
| ------------------------ | ------------------------------------------------------------------ | ------- |
| `gateway.enabled`        | Render GKE-managed Gateway API routing                             | `false` |
| `gateway.hostname`       | Delegated public hostname supplied through protected configuration | `""`    |
| `gateway.certificateMap` | Existing Certificate Manager map name                              | `""`    |
| `gateway.addressName`    | Existing global static address name                                | `""`    |
| `gateway.securityPolicy` | Existing Cloud Armor security policy name                          | `""`    |

### Controller release switches

| Name                                           | Description                                                                            | Value   |
| ---------------------------------------------- | -------------------------------------------------------------------------------------- | ------- |
| `keda.enabled`                                 | Install pinned KEDA in the controller phase                                            | `false` |
| `external-secrets.enabled`                     | Install pinned ESO in the controller phase                                             | `false` |
| `sealed-secrets.enabled`                       | Install pinned Sealed Secrets in the controller phase                                  | `false` |
| `kube-prometheus-stack.enabled`                | Install pinned monitoring in its own release phase                                     | `false` |
| `keda.crds.install`                            | Keep false; definitions ship in this chart or the separately owned Terraform bootstrap | `false` |
| `external-secrets.installCRDs`                 | Keep false; native chart definitions have one owner                                    | `false` |
| `external-secrets.replicaCount`                | ESO controller replicas                                                                | `2`     |
| `external-secrets.leaderElect`                 | Elect the active ESO controller                                                        | `true`  |
| `external-secrets.webhook.replicaCount`        | ESO admission webhook replicas                                                         | `2`     |
| `external-secrets.certController.replicaCount` | ESO certificate controller replicas                                                    | `2`     |
| `kube-prometheus-stack.crds.enabled`           | Keep false; native chart definitions have one owner                                    | `false` |

### Namespace traffic boundaries

| Name                          | Description                                                                      | Value  |
| ----------------------------- | -------------------------------------------------------------------------------- | ------ |
| `network.enabled`             | Isolate IIS, SQL and generator namespaces with default-deny policies             | `true` |
| `network.gatewaySources`      | Reviewed Google frontend and health-check source CIDRs                           | `[]`   |
| `network.extraDnsSources`     | Optional node-local DNS addresses as explicit CIDRs                              | `[]`   |
| `network.monitoringNamespace` | Namespace permitted to scrape private application metrics                        | `""`   |
| `network.generatorNamespace`  | Isolated manually controlled traffic-generator namespace                         | `""`   |
| `network.generatorVip`        | Approved public HTTPS VIP as a /32 CIDR; empty admits zero generator HTTP egress | `""`   |

### Scheduled database recovery archives

| Name                                      | Description                                                                        | Value         |
| ----------------------------------------- | ---------------------------------------------------------------------------------- | ------------- |
| `backups.enabled`                         | Enable the scheduled exporter whenever the managed SQL instance is enabled         | `true`        |
| `backups.suspend`                         | Suspend scheduling while preserving staging and identity resources for maintenance | `false`       |
| `backups.schedule`                        | Kubernetes cron schedule; defaults to every six hours                              | `""`          |
| `backups.timeZone`                        | IANA timezone used to interpret the schedule                                       | `""`          |
| `backups.image`                           | Immutable private backup worker image including @sha256                            | `""`          |
| `backups.startingDeadlineSeconds`         | Maximum delayed scheduling window                                                  | `1800`        |
| `backups.activeDeadlineSeconds`           | Maximum duration of one export Job                                                 | `14400`       |
| `backups.sqlTimeoutSeconds`               | Native SQL statement deadline                                                      | `3600`        |
| `backups.maxBytes`                        | Maximum admitted native file or complete restore-chain size                        | `34359738368` |
| `backups.storage.bucket`                  | Dedicated Terraform-created private archive bucket                                 | `""`          |
| `backups.storage.prefix`                  | Isolated recovery-chain prefix; choose a fresh prefix after restoring the source   | `""`          |
| `backups.serviceAccount.name`             | Kubernetes dumper identity bound by Terraform                                      | `""`          |
| `backups.serviceAccount.gcpEmail`         | Keyless Google service-account identity from Terraform                             | `""`          |
| `backups.staging.claimName`               | Retained shared native backup staging claim                                        | `""`          |
| `backups.staging.storageClass`            | Empty selects the SQL storage class                                                | `""`          |
| `backups.staging.size`                    | Persistent native staging capacity                                                 | `""`          |
| `backups.database.name`                   | Source database in FULL recovery mode                                              | `""`          |
| `backups.database.server`                 | Empty selects the managed SQL service; override for an equivalent mounted target   | `""`          |
| `backups.database.username`               | SQL administrator used for native backup verification                              | `""`          |
| `backups.database.credentialsSecret`      | Empty selects sql.credentialsSecret                                                | `""`          |
| `backups.database.passwordKey`            | Existing Secret key containing the SQL credential                                  | `""`          |
| `backups.database.trustServerCertificate` | Explicit development trust override for the SQL server certificate                 | `false`       |
| `backups.resources`                       | Bounded archive worker CPU and memory resources                                    | `{}`          |

### IIS custom-resource autoscaling

| Name                                      | Description                                                                     | Value   |
| ----------------------------------------- | ------------------------------------------------------------------------------- | ------- |
| `iisAutoscaling.mode`                     | hpa uses native resource scaling; keda renders mutually exclusive ScaledObjects | `""`    |
| `iisAutoscaling.pollingInterval`          | KEDA observation interval in seconds                                            | `30`    |
| `iisAutoscaling.cooldownPeriod`           | KEDA idle cooldown in seconds                                                   | `300`   |
| `iisAutoscaling.prometheus.enabled`       | Add an independently measured external traffic-pressure signal                  | `false` |
| `iisAutoscaling.prometheus.serverAddress` | Operator-supplied Prometheus endpoint                                           | `""`    |
| `iisAutoscaling.prometheus.readQuery`     | PromQL returning one read-tier pressure value                                   | `""`    |
| `iisAutoscaling.prometheus.writeQuery`    | PromQL returning one write-tier pressure value                                  | `""`    |
| `iisAutoscaling.prometheus.threshold`     | Positive pressure target per replica                                            | `""`    |

### Observability resources

| Name                  | Description                                                             | Value   |
| --------------------- | ----------------------------------------------------------------------- | ------- |
| `monitoring.enabled`  | Render IIS ServiceMonitors after Prometheus operator CRDs are available | `false` |
| `monitoring.interval` | Metrics scrape interval                                                 | `""`    |
| `monitoring.labels`   | Labels used by the existing Prometheus ServiceMonitor selector          | `{}`    |

### Sealed bootstrap references

| Name                                       | Description                                                          | Value   |
| ------------------------------------------ | -------------------------------------------------------------------- | ------- |
| `secrets.bootstrapSealed.enabled`          | Render encrypted bootstrap SealedSecrets in the two owned namespaces | `false` |
| `secrets.bootstrapSealed.sqlEncryptedData` | Namespace-bound encrypted token data for the SQL namespace           | `{}`    |
| `secrets.bootstrapSealed.iisEncryptedData` | Namespace-bound encrypted token data for the IIS namespace           | `{}`    |

### Manual load studies

| Name                           | Description                                                                                  | Value      |
| ------------------------------ | -------------------------------------------------------------------------------------------- | ---------- |
| `load.enabled`                 | Create one explicitly selected, bounded benchmark Job and retained report storage            | `false`    |
| `load.image`                   | Immutable private benchmark image including @sha256                                          | `""`       |
| `load.profile`                 | Profile basename from files/load                                                             | `""`       |
| `load.studyId`                 | Comparison family shared across capacity points and distinct across configurations           | `""`       |
| `load.capacity`                | Declared capacity coordinate verified through the configured Prometheus query                | `1`        |
| `load.trial`                   | Repeated-trial coordinate; a new study or trial creates a new Job identity                   | `1`        |
| `load.controller`              | Expected static or pid server mode; observed headers verify the label                        | `""`       |
| `load.client`                  | async or threads public SDK execution                                                        | `""`       |
| `load.target`                  | Logical gateway, iis or api endpoint alias for measured edge attribution                     | `""`       |
| `load.configurationSecret`     | Existing generator-namespace Secret with API endpoints, Prometheus URL and capacity query    | `""`       |
| `load.allowWrites`             | Permit persistent positive inventory corrections against an isolated fixture                 | `false`    |
| `load.seed`                    | Reproducible workload-shape seed                                                             | `20261213` |
| `load.bindAddress`             | Metrics listener bind address                                                                | `""`       |
| `load.metricsPort`             | Private metrics listener port                                                                | `9090`     |
| `load.holdSeconds`             | Retain completed metrics for at least two scrape intervals before Job exit                   | `45`       |
| `load.activeDeadlineSeconds`   | Hard Job lifetime budget including work, drain and final scrapes                             | `900`      |
| `load.ttlSecondsAfterFinished` | Finished Job retention; raw reports use separate retained storage                            | `3600`     |
| `load.reports.existingClaim`   | Existing report PVC; empty creates a retained claim                                          | `""`       |
| `load.reports.storageClass`    | Storage class for a generated report claim                                                   | `""`       |
| `load.reports.size`            | Requested report storage                                                                     | `""`       |
| `load.resources`               | Bounded generator CPU and memory; inspect saturation before attributing limits to the target | `{}`       |

### Scaling and traffic dashboards

| Name                              | Description                                                                                     | Value   |
| --------------------------------- | ----------------------------------------------------------------------------------------------- | ------- |
| `monitoring.dashboards.enabled`   | Provision source-generated scaling, pool-capacity and measured traffic-map dashboards           | `false` |
| `monitoring.dashboards.namespace` | Grafana dashboard namespace; empty selects network.monitoringNamespace                          | `""`    |
| `monitoring.dashboards.labels`    | Existing Grafana dashboard sidecar selection labels                                             | `{}`    |
| `monitoring.rules.enabled`        | Install topology and cross-OS resource recording rules                                          | `false` |
| `load.capacityUnit`               | replicas, cpu-cores, memory-gib or nodes; keep the same geometry throughout a comparison family | `""`    |
| `load.prometheusPort`             | Private in-cluster Prometheus query port permitted by the generator NetworkPolicy               | `9090`  |
| `monitoring.stack`                | Logical deployment scope shared by runtime and benchmark metrics                                | `""`    |

### Queued API and collector services

| Name                                           | Description                                                                                 | Value   |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------- | ------- |
| `queued.enabled`                               | Enable Linux Kafka admission, cached reads and collectors alongside the IIS static frontend | `false` |
| `queued.image`                                 | Immutable services/api image including @sha256, shared by API and collector commands        | `""`    |
| `queued.routeTraffic`                          | Route the public business API allowlist through the queued services                         | `false` |
| `queued.port`                                  | Private API and collector operational listener                                              | `8080`  |
| `queued.bindAddress`                           | Pod listener interface, independently overrideable                                          | `""`    |
| `queued.surge`                                 | Maximum extra replicas per role during rollout                                              | `1`     |
| `queued.terminationSeconds`                    | Grace budget covering bounded SQL, Kafka drain and owned HTTP threads                       | `90`    |
| `queued.read.secret`                           | Existing namespaced Secret containing complete Settings inputs for the read API             | `""`    |
| `queued.read.replicas`                         | Initial read API count                                                                      | `1`     |
| `queued.read.maxReplicas`                      | KEDA read ceiling, included in SQL admission                                                | `2`     |
| `queued.read.threads`                          | HTTP threads and SQL connection ceiling per read API pod                                    | `2`     |
| `queued.write.secret`                          | Existing namespaced Secret containing complete Settings inputs for Kafka write admission    | `""`    |
| `queued.write.replicas`                        | Initial write API count                                                                     | `1`     |
| `queued.write.maxReplicas`                     | KEDA write-admission ceiling, included in SQL admission                                     | `2`     |
| `queued.write.threads`                         | HTTP threads and SQL connection ceiling per write API pod                                   | `2`     |
| `queued.collector.secret`                      | Existing namespaced Secret containing complete Settings inputs for durable consumers        | `""`    |
| `queued.collector.replicas`                    | Initial collector count                                                                     | `1`     |
| `queued.collector.maxReplicas`                 | Collector ceiling, bounded by topic partitions and the SQL budget                           | `2`     |
| `queued.collector.threads`                     | Operational HTTP threads; the serial SQL consumer reserves one additional connection        | `1`     |
| `queued.resources`                             | CPU and memory for each API or collector pod                                                | `{}`    |
| `queued.dependencyEgress`                      | Explicit NetworkPolicy egress entries for configured SQL, Kafka and Dragonfly targets       | `[]`    |
| `queued.autoscaling.enabled`                   | Use KEDA as the sole replica owner for all queued roles                                     | `true`  |
| `queued.autoscaling.cpuPercent`                | CPU utilization target                                                                      | `65`    |
| `queued.autoscaling.memoryPercent`             | Memory utilization target                                                                   | `75`    |
| `queued.autoscaling.prometheus.enabled`        | Add a reviewed traffic, connection or consumer-lag metric to resource triggers              | `false` |
| `queued.autoscaling.prometheus.serverAddress`  | Prometheus endpoint supplied by deployment configuration                                    | `""`    |
| `queued.autoscaling.prometheus.readQuery`      | Scalar read-pressure query scoped to this deployment                                        | `""`    |
| `queued.autoscaling.prometheus.writeQuery`     | Scalar write-admission query scoped to this deployment                                      | `""`    |
| `queued.autoscaling.prometheus.collectorQuery` | Scalar retained-lag query scoped to this consumer group                                     | `""`    |
| `queued.autoscaling.prometheus.threshold`      | Positive average pressure target per replica                                                | `""`    |

### Optional queued backing services

| Name                            | Description                                                           | Value   |
| ------------------------------- | --------------------------------------------------------------------- | ------- |
| `backing.enabled`               | Render operator-managed Kafka and Dragonfly alongside queued services | `false` |
| `backing.controllerNamespace`   | Namespace hosting the selected backing operators                      | `""`    |
| `backing.controlPlaneEgress`    | Explicit Kubernetes API egress rules for the Kafka entity operators   | `[]`    |
| `backing.kafka.enabled`         | Deploy a three-member combined Kafka controller and broker quorum     | `true`  |
| `backing.kafka.name`            | Kafka cluster identity and bootstrap DNS prefix                       | `""`    |
| `backing.kafka.version`         | Kafka version supported by the pinned Strimzi operator                | `""`    |
| `backing.kafka.image`           | Reviewed immutable Strimzi Kafka image including @sha256              | `""`    |
| `backing.kafka.replicas`        | Combined broker/controller replicas, with a minimum of three          | `3`     |
| `backing.kafka.storage`         | Persistent volume size for each quorum member                         | `""`    |
| `backing.kafka.storageClass`    | CSI storage class for broker log volumes                              | `""`    |
| `backing.kafka.resources`       | Per-broker requests and limits                                        | `{}`    |
| `backing.kafka.topic`           | Durable order topic consumed by the SQL writers                       | `""`    |
| `backing.kafka.deadLetterTopic` | Invalid-order topic retained for diagnosis                            | `""`    |
| `backing.kafka.consumerGroup`   | Collector consumer group and exact Kafka ACL scope                    | `""`    |
| `backing.cache.enabled`         | Deploy the Dragonfly primary and asynchronous replica                 | `true`  |
| `backing.cache.name`            | Dragonfly custom resource and primary-following Service name          | `""`    |
| `backing.cache.image`           | Reviewed immutable Dragonfly server image including @sha256           | `""`    |
| `backing.cache.replicas`        | Total cache pods, including one primary and at least one replica      | `2`     |
| `backing.cache.passwordSecret`  | Existing same-namespace Secret containing the cache credential        | `""`    |
| `backing.cache.passwordKey`     | Password field in the existing cache Secret                           | `""`    |
| `backing.cache.maxMemory`       | Dragonfly maxmemory bound below the container memory limit            | `""`    |
| `backing.cache.resources`       | Per-cache-pod requests and limits                                     | `{}`    |

### Queued backing controller switches

| Name                                          | Description                                                             | Value   |
| --------------------------------------------- | ----------------------------------------------------------------------- | ------- |
| `strimzi-kafka-operator.enabled`              | Install the pinned Kafka operator during the controller phase           | `false` |
| `strimzi-kafka-operator.createAggregateRoles` | Keep aggregate user roles outside the operator installation             | `false` |
| `strimzi-kafka-operator.nodeSelector`         | Core Linux placement for the Kafka operator                             | `{}`    |
| `strimzi-kafka-operator.tolerations`          | Core-node tolerations for the Kafka operator                            | `[]`    |
| `strimzi-kafka-operator.podDisruptionBudget`  | Preserve one Kafka operator during voluntary disruption                 | `{}`    |
| `strimzi-kafka-operator.replicas`             | Kafka operator replicas with leader election                            | `2`     |
| `strimzi-kafka-operator.watchNamespaces`      | Explicit application namespaces containing managed Kafka resources      | `[]`    |
| `dragonfly-operator.enabled`                  | Install the pinned Dragonfly operator during the controller phase       | `false` |
| `dragonfly-operator.createAggregateRoles`     | Keep aggregate user roles outside the cache operator installation       | `false` |
| `dragonfly-operator.manager`                  | Bounded core Linux placement and resources for the cache controller     | `{}`    |
| `dragonfly-operator.podDisruptionBudget`      | Preserve one cache operator during voluntary disruption                 | `{}`    |
| `dragonfly-operator.replicaCount`             | Cache operator replicas with leader election                            | `2`     |
| `dragonfly-operator.crds.install`             | Keep false; compiled native CRDs have a separate owner                  | `false` |
| `dragonfly-operator.watchNamespaces`          | Comma-separated explicit application namespaces watched by the operator | `""`    |

