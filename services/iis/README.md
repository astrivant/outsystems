# IIS read/write service

<!-- toc:start -->
**Table of contents**

- [IIS read/write service](#iis-readwrite-service)
<!-- toc:end -->

The Windows image serves the existing storefront and a bounded ASP.NET Framework
surrogate API. `LAB_ROLE` selects read or write handling. `IIS_IP_ADDRESS` and
`IIS_PORT` configure the listener at startup; the Helm equivalents are
`iis.bindAddress` and `iis.port`.

The read tier returns the synthetic catalog. The write tier accepts an item and
UUID retry identity, then applies the stock change and order insertion in one SQL
transaction. A repeated identity returns its original order's current stock;
a different item with the same identity receives a conflict. Per-process SQL
pools, admission waits and request bodies have explicit limits. Sequential IIS
recycle and one worker process keep per-pod connection accounting consistent.

`Initialize.ps1` runs as a separate, bounded Job. It creates the synthetic database,
read/write logins and tables through parameter-bound SQL. Existing stock and order
history survive repeated initialization. Runtime pods receive only their selected
role password. SQL sessions use encryption and the lab's self-signed-certificate
trust setting.

`/healthz`, `/readyz` and `/metrics` expose process, SQL-path and local request
status. The public Gateway exposes the storefront and business API paths.
The Windows image build probes the actual IIS handlers. Cross-OS SQL integration
and shutdown under active SQL work are cluster acceptance checks.
