# OutSystems database restore

<!-- toc:start -->
**Table of contents**

- [Project and license](#project-and-license)
- [Parameters](#parameters)
  - [Restore admission](#restore-admission)
  - [Worker delivery](#worker-delivery)
  - [Native staging placement](#native-staging-placement)
<!-- toc:end -->

Restore a selected full/log chain into an explicitly confirmed SQL target. This chart installs one operator-controlled Job, with a read-only bucket identity and a retained staging claim already mounted by the SQL server.

Quiesce application writers, create a final safety export, and suspend the main chart's backup CronJob before installation. Supply the final immutable manifest object, exact target database confirmation, replacement approval, immutable worker image and protected Terraform restore outputs. See [database recovery](../../docs/database-recovery.md) for commands, ordering and cancellation recovery.

The Job verifies the complete archive chain and every native backup checksum before replacing live data. A cancelled native restore can leave the target in RESTORING; rerun the same explicitly selected chain before reopening traffic.

See [database recovery](../../docs/database-recovery.md#manual-restore) for the
installation command, protected values, writer quiescence and retry procedure.

The `templates/restore/` directory keeps its Job and ServiceAccount in separate
files. Its helper requires explicit target and replacement admission before
rendering either resource.

## Project and license

The [public source](https://github.com/astrivant/outsystems) owns this chart.
Its [Apache 2.0 license](LICENSE) and [attribution notice](NOTICE) ship in the chart
archive; upstream dependency notices remain beside their distributions.

## Parameters

### Restore admission

| Name                            | Description                                                                         | Value   |
| ------------------------------- | ----------------------------------------------------------------------------------- | ------- |
| `restore.manifest`              | Explicit immutable final manifest object in the backup bucket                       | `""`    |
| `restore.confirmDatabase`       | Exact target database confirmation                                                  | `""`    |
| `restore.replaceExisting`       | Explicit approval to replace the live target                                        | `false` |
| `restore.writesQuiesced`        | Operator confirmation that application writers and the backup CronJob are suspended | `false` |
| `restore.activeDeadlineSeconds` | Maximum Job duration                                                                | `14400` |

### Worker delivery

| Name                              | Description                                                 | Value         |
| --------------------------------- | ----------------------------------------------------------- | ------------- |
| `image`                           | Immutable private worker image including @sha256            | `""`          |
| `serviceAccount.name`             | Kubernetes reader identity bound by Terraform               | `""`          |
| `serviceAccount.gcpEmail`         | Read-only Google service-account identity from Terraform    | `""`          |
| `storage.bucket`                  | Private archive bucket                                      | `""`          |
| `storage.prefix`                  | Source recovery-chain prefix                                | `""`          |
| `staging.claimName`               | Existing native staging claim mounted by the SQL server     | `""`          |
| `database.name`                   | Target database                                             | `""`          |
| `database.server`                 | Target SQL endpoint including its port                      | `""`          |
| `database.username`               | SQL restore administrator                                   | `""`          |
| `database.credentialsSecret`      | Existing SQL administrator Secret in this release namespace | `""`          |
| `database.passwordKey`            | SQL credential key                                          | `""`          |
| `database.trustServerCertificate` | Explicit development trust override                         | `false`       |
| `limits.maxBytes`                 | Maximum total native restore-chain bytes                    | `34359738368` |
| `limits.sqlTimeoutSeconds`        | Native SQL statement deadline                               | `3600`        |
| `resources`                       | Bounded restore worker resources                            | `{}`          |

### Native staging placement

| Name                       | Description                                                 | Value |
| -------------------------- | ----------------------------------------------------------- | ----- |
| `placement.nodeSelector`   | SQL node-group eligibility for the retained staging volume  | `{}`  |
| `placement.tolerations`    | SQL node-group scheduling tolerations                       | `[]`  |
| `placement.sqlPodSelector` | SQL pod labels used for required same-node staging affinity | `{}`  |
