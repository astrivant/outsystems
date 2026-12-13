# Database recovery worker

<!-- toc:start -->
**Table of contents**

- [Database recovery worker](#database-recovery-worker)
<!-- toc:end -->

The worker exposes `outsystems database dump`, `inspect`, `prepare` and `restore`.
It uses Microsoft's Python SQL driver and Google's Cloud Storage SDK. Native SQL
files are checksummed, streamed into tar.gz archives and published before the
recovery checkpoint advances.

From the repository root, with Linux Docker available:

```bash
docker build --file services/backup/Dockerfile --target production \
  --tag outsystems-backup:local .
docker run --rm outsystems-backup:local database --help
docker build --file services/backup/Dockerfile --target development \
  --tag outsystems-backup:development .
docker run --rm outsystems-backup:development
```

Both targets use the same locked runtime, UID/GID 10001 and Tini as PID 1.
The development target opens command help for local inspection. The production
chart supplies workload identity, existing SQL Secret references and a shared
persistent staging mount. See [recovery operations](../../docs/database-recovery.md)
for required inputs and manual restore commands. Build and help smoke tests
exercise image construction; the opt-in native SQL fixture checks real recovery.
