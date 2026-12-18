# Database recovery

<!-- toc:start -->
**Table of contents**

- [Recovery boundaries](#recovery-boundaries)
- [Scheduled collection](#scheduled-collection)
- [Storage and authentication](#storage-and-authentication)
- [Interruption and publication](#interruption-and-publication)
- [Manual restore](#manual-restore)
- [Verification and deployment](#verification-and-deployment)
- [References](#references)
<!-- toc:end -->

OutSystems creates one full SQL Server backup, then a transaction-log increment
on each scheduled run. The default schedule is every six hours in UTC. The SQL
engine captures inserts, updates, deletes and transactional ordering, including
changes that a timestamp-based row export would miss.

## Recovery boundaries

The first archive establishes the database baseline. Each subsequent manifest
advances the exclusive end LSN from the preceding manifest. SQL Server can retain
physical log overlap for recovery; the manifest chain records each new logical
interval once. Database-family and recovery-fork identifiers must match. Gaps,
repeated end positions and branch changes stop publication.

The baseline represents the current database and its recovery coordinates.
Transaction-log archives preserve subsequent changes. Earlier historical events
follow the source database's existing history-retention policy.

Each tar.gz contains exactly `manifest.json` and `database.native`. Metadata
records the native SHA-256, byte count, full/log category, backup-set UUID, exact
LSNs and immutable predecessor. SQL backup checksums are enabled and verified.
A restore verifies the entire selected chain and every downloaded native header
before changing the target database.

## Scheduled collection

[`helm/outsystems/values.yaml`](../helm/outsystems/values.yaml) enables
`backups.enabled` by default. The CronJob is rendered when `sql.enabled` is also
true. Required deployment inputs are an immutable backup-worker image, the archive
bucket and its Workload Identity email. Database credentials come from an existing
Secret reference, defaulting to the SQL administrator Secret. A dedicated SQL
principal can be supplied through `backups.database` with the SQL backup and
metadata permissions needed by the native operations.

The six-hour schedule, time zone, suspend switch, job deadlines, resources,
staging capacity and SQL timeout are configurable. `concurrencyPolicy: Forbid`
prevents overlapping scheduled jobs. A session-owned SQL application lock excludes
competing recovery operations, including an explicitly confirmed restore.

The SQL writer and recovery workers mount the same persistent staging claim at
`/var/opt/mssql/backup`. Required pod affinity and the SQL-write placement class
keep both sides on the RWO volume's node. The claim is retained on chart removal.
The default allocation is 40 GiB; the restore's admitted native chain is capped
at 32 GiB. Size the claim for the complete selected chain plus any pending dump,
and reserve database-volume space for relocated data and log files.

For an immediate first archive after installation, use the existing CronJob template:

```bash
kubectl --namespace sql-data create job sql-backup-initial --from=cronjob/sql-backup
kubectl --namespace sql-data logs job/sql-backup-initial --follow
```

The SQL application lock also serializes this manual run with scheduled work.

Source databases require FULL recovery. New bootstrap databases receive that
setting. For an existing database, load SQL credentials through your existing
protected environment and explicitly admit the change:

```bash
poetry run outsystems database prepare --confirm-database outsystems
```

`SQL_SERVER`, `SQL_USER`, `SQL_PASSWORD` and optionally `SQL_DATABASE` supply that
operation. Preparation leaves existing data intact; the next dump creates the
full baseline. Preparation operates independently of bucket authentication.

Keep other transaction-log backup writers disabled for this chain. A separate
log backup can remove an interval from the sequence. A new recovery fork requires
a fresh object prefix and full baseline, while earlier prefixes remain retained.

## Storage and authentication

[`terraform/modules/backups`](../terraform/modules/backups/README.md) creates a
new, independent GCS archive bucket through the OutSystems platform root. Its
lifecycle is separate from the Terraform state bucket. The module enables uniform
bucket-level access, public-access prevention and versioning, and prevents bucket
destruction through the ordinary plan. Full/log chains have indefinite retention;
removal requires a separate reviewed recovery-retention procedure.

GKE Workload Identity binds two namespaced Kubernetes service accounts to separate
Google identities. The publisher can create archives/manifests and read its
configured prefix. Its mutable object permission is restricted to that prefix's
`state.json`. The restore identity has read-only access to the selected prefix.
Neither worker receives a service-account key file. Namespaces and account names
are configurable and propagate into the Terraform binding and Helm values.

SQL passwords stay in referenced Kubernetes Secrets. SQL TLS certificate
validation is enabled by default. Supply a server certificate whose trusted issuer
and DNS identity match the selected endpoint, and include any private issuer in
the worker image's trust store. Bucket traffic uses the official Python SDK's
HTTPS transport and ADC credential chain. Native archives and tar metadata contain
readable database material; gzip is compression. GCS provides server-side
encryption at rest, while the staging PVC follows its configured disk encryption
and cluster access controls. Access to both is privileged database access.

## Interruption and publication

Before SQL creates a native file, the publisher reserves its UUID and predecessor
with a generation-conditional GCS checkpoint write. The native file remains on
the shared PVC until both immutable objects exist and the final cursor update
succeeds. Upload or cursor failures resume that exact file. This matters because
a completed log backup can already have advanced SQL's log-truncation boundary.

The uploader hashes the native bytes again while streaming and aborts publication
if they differ. Create-only object writes and generation-conditional checkpoints
fence concurrent or conflicting attempts. SDK calls have bounded retries; signals
request cooperative SQL cancellation and archive interruption.

A failed native backup can leave a partial file. Preserve the pending checkpoint,
inspect SQL backup history and the file, and repair that attempt before resuming.
If SQL history records a completed backup whose persistent file is lost, the
worker stops for recovery intervention. Replacing it with a later log backup can
create a permanent gap. Keep the retained claim through retries and upgrades.

## Manual restore

Restore is a separate chart, [`helm/outsystems-restore`](../helm/outsystems-restore/README.md).
It creates one ordinary Job and a read-only bucket service account. Installation
requires the selected immutable manifest, the exact target database name,
`replaceExisting: true` and `writesQuiesced: true`.

1. Stop writers, drain pending transactions and take a final safety backup through
   your established database procedure. Suspend the dump CronJob during recovery.
2. Obtain `restore_values` from the platform Terraform output through the
   protected configuration path. Prepare an ephemeral values file containing those
   storage/account references, the worker image digest, existing SQL credential
   Secret reference, existing staging claim and explicit restore confirmations.
   Keep project-specific values outside Git.
3. From this checkout, with `RESTORE_VALUES` pointing at that protected file:

   ```bash
   helm install sql-recovery helm/outsystems-restore \
     --namespace sql-data --values "$RESTORE_VALUES" \
     --wait --wait-for-jobs --timeout 4h
   kubectl --namespace sql-data logs job/sql-recovery --follow
   ```

4. Validate application rows and database readiness, remove the completed restore
   release, then reopen writers. A restore to the original source starts a new
   recovery fork: select a new prefix, reconcile its Terraform IAM conditions,
   and resume dumps with a fresh full baseline.

The default namespace and placement target the managed SQL writer. Override
`database.server`, `database.name`, `placement`, and `staging.claimName` when
restoring another live instance. That instance must see the shared claim at the
same absolute staging path. Recovery network policies belong to the main chart;
retain them, or provide equivalent access when using the restore chart elsewhere.

The restore checks all selected files, applies the full backup and each log with
`NORECOVERY`, then completes `RECOVERY` and returns the target to multi-user mode.
Cancellation during native restore can leave the target in RESTORING. Rerun the
complete confirmed sequence from its full baseline. The Job has zero automatic
retries so an operator controls each destructive attempt.

To inspect a chain independently of SQL, supply bucket authentication and the
`OUTSYSTEMS_BACKUP_BUCKET`/`OUTSYSTEMS_BACKUP_PREFIX` environment inputs:

```bash
poetry run outsystems database inspect --manifest "$BACKUP_MANIFEST"
```

## Verification and deployment

`poetry run pytest tests/backups -q` checks interruption recovery, exact LSN
continuity, archive corruption and restore admission with synthetic adapters.
The opt-in native fixture exercises a full backup plus two increments against a
disposable SQL Server, then checks committed inserts, updates and deletes:

```bash
poetry run pytest tests/backups/test_native.py --native-sql -q --log-cli-level=INFO
```

Use a Linux/amd64 Docker host for Microsoft's supported SQL container runtime.
The fixture generates a temporary password in memory, binds only localhost and
removes its container in cleanup. On a Mac with Homebrew OpenSSL 3, the client
may require `DYLD_LIBRARY_PATH="$(brew --prefix openssl@3)/lib"` on that invocation.
Microsoft's supported server host remains Linux/amd64. Ordinary source checks skip this fixture;
Linux CI selects it explicitly. Strict Helm properties exercise both charts
against the frozen three-patch compatibility matrix, and mocked Terraform plans
check bucket retention and scoped identity bindings.

Infrastructure remains staged until the ordinary reviewed deployment. Enabling
it allocates the dedicated staging disk and archive storage, with ongoing GCS
storage and request charges. Review capacity, regional prices and the expected
full/log volume before applying the plan.

## References

- [Microsoft: transaction-log backups](https://learn.microsoft.com/en-us/sql/relational-databases/backup-restore/transaction-log-backups-sql-server).
- [Microsoft: full-recovery restore sequence](https://learn.microsoft.com/en-us/sql/relational-databases/backup-restore/complete-database-restores-full-recovery-model).
- [Google: Cloud Storage Python Blob API](https://docs.cloud.google.com/python/docs/reference/storage/latest/google.cloud.storage.blob.Blob).
