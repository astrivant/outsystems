# OutSystems chart

<!-- toc:start -->
**Table of contents**

- [Configure](#configure)
- [Credentials and public routing](#credentials-and-public-routing)
- [Traffic isolation](#traffic-isolation)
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
<!-- toc:end -->

The chart separates Windows IIS read/write Deployments and HPAs from one persistent
Linux SQL writer. Parent values enable pinned upstream KEDA, ESO, Sealed Secrets
and monitoring dependencies independently. Install controllers and their CRDs
before enabling namespaced runtime resources.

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

| Name             | Description                                 | Value |
| ---------------- | ------------------------------------------- | ----- |
| `namespaces.iis` | Windows frontend and API namespace          | `""`  |
| `namespaces.sql` | Persistent SQL and runtime secret namespace | `""`  |

### IIS role services

| Name                                 | Description                                                                                                | Value |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------- | ----- |
| `iis.image`                          | Immutable private Windows image reference including @sha256                                                | `""`  |
| `iis.bindAddress`                    | Literal bind address or * for all pod interfaces                                                           | `""`  |
| `iis.port`                           | IIS container listener port                                                                                | `80`  |
| `iis.read.replicas`                  | Initial read replicas                                                                                      | `1`   |
| `iis.read.maxReplicas`               | Read-only HPA ceiling                                                                                      | `2`   |
| `iis.write.replicas`                 | Initial write replicas                                                                                     | `1`   |
| `iis.write.maxReplicas`              | Write-only HPA ceiling                                                                                     | `2`   |
| `iis.runtime.workerProcesses`        | auto derives the worker ceiling from CPU, memory and SQL budgets; a quoted integer selects a fixed ceiling | `""`  |
| `iis.runtime.maxWorkerProcesses`     | Absolute IIS worker-process ceiling                                                                        | `64`  |
| `iis.runtime.minimumWorkerMemoryMiB` | Minimum private-memory allocation used when selecting a process count                                      | `256` |
| `iis.runtime.memoryReservePercent`   | Pod memory percentage retained outside worker private-memory watermarks                                    | `25`  |
| `iis.resources`                      | Per-pod requests and limits                                                                                | `{}`  |
| `iis.cpuPercent`                     | CPU utilization target                                                                                     | `65`  |
| `iis.memoryPercent`                  | Memory utilization target                                                                                  | `75`  |
| `iis.connectionPool`                 | Total SQL connection budget shared across the pod worker processes                                         | `8`   |
| `iis.sqlSecret`                      | Existing per-role runtime credentials in the IIS namespace                                                 | `""`  |
| `iis.readServer`                     | Read-only SQL endpoint; empty uses the single writer                                                       | `""`  |
| `iis.surge`                          | Maximum rollout surge per tier                                                                             | `1`   |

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

| Name                                           | Description                                           | Value   |
| ---------------------------------------------- | ----------------------------------------------------- | ------- |
| `keda.enabled`                                 | Install pinned KEDA in the controller phase           | `false` |
| `external-secrets.enabled`                     | Install pinned ESO in the controller phase            | `false` |
| `sealed-secrets.enabled`                       | Install pinned Sealed Secrets in the controller phase | `false` |
| `kube-prometheus-stack.enabled`                | Install pinned monitoring in its own release phase    | `false` |
| `keda.crds.install`                            | CRDs are installed by the separate bootstrap owner    | `false` |
| `external-secrets.installCRDs`                 | CRDs are installed by the separate bootstrap owner    | `false` |
| `external-secrets.replicaCount`                | ESO controller replicas                               | `2`     |
| `external-secrets.leaderElect`                 | Elect the active ESO controller                       | `true`  |
| `external-secrets.webhook.replicaCount`        | ESO admission webhook replicas                        | `2`     |
| `external-secrets.certController.replicaCount` | ESO certificate controller replicas                   | `2`     |
| `kube-prometheus-stack.crds.enabled`           | CRDs are installed by the separate bootstrap owner    | `false` |

### Namespace traffic boundaries

| Name                          | Description                                                                      | Value  |
| ----------------------------- | -------------------------------------------------------------------------------- | ------ |
| `network.enabled`             | Isolate IIS, SQL and generator namespaces with default-deny policies             | `true` |
| `network.gatewaySources`      | Reviewed Google frontend and health-check source CIDRs                           | `[]`   |
| `network.extraDnsSources`     | Optional node-local DNS addresses as explicit CIDRs                              | `[]`   |
| `network.monitoringNamespace` | Namespace permitted to scrape private application metrics                        | `""`   |
| `network.generatorNamespace`  | Isolated manually controlled traffic-generator namespace                         | `""`   |
| `network.generatorVip`        | Approved public HTTPS VIP as a /32 CIDR; empty admits zero generator HTTP egress | `""`   |

