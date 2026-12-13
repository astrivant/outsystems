# API and Python client

<!-- toc:start -->
**Table of contents**

- [API and Python client](#api-and-python-client)
<!-- toc:end -->

The Python queued API and IIS direct API share work envelopes and durable receipt
resources. Use the [Python client](../pkg/outsystems-client/README.md) for pooled sync
or async calls, inventory management and load traffic.

| Route | Request | Queued Python API | Direct IIS API |
| --- | --- | --- | --- |
| `GET /demo/read/items` | Optional `fresh=true` | Cached catalog, or authoritative SQL when fresh | Authoritative SQL catalog |
| `POST /demo/write/orders` | `requestId`, `itemId` | 202 broker admission | 200 completion or 409 rejection |
| `GET /demo/read/orders/<UUID>` | Stable order identity | 202 pending, 200 complete, 409 rejected | Same receipt states |
| `POST /demo/write/inventory-adjustments` | `requestId`, `itemId`, `delta` | 202 broker admission | 200 completion or 409 rejection |
| `GET /demo/read/inventory-adjustments/<UUID>` | Stable correction identity | 202 pending, 200 complete, 409 rejected | Same receipt states |

IDs are UUID strings. Existing catalog IDs are `airwave`, `field` and `link`.
A signed `delta` is an exact nonzero integer between -1,000,000 and 1,000,000.
SQL stock stays between zero and 2,147,483,647. Corrections change stock for existing
items; the catalog lifecycle is separate.

Terminal JSON includes `requestId`, `itemId`, `state` and commit-time `stock`, plus
`delta` for corrections. A pending lookup carries `requestId` and `state="queued"`.
A changed payload under the same identity receives 409. IDs are scoped by operation
resource. A stored rejection retains its original stock and outcome after later
inventory changes.

The queued API uses the read-only SQL principal. Its collector uses the writer
principal to apply orders or corrections atomically, persist receipts, invalidate
the catalog cache and commit Kafka offsets. Correction records carry
`operation="adjust-stock"`; ordinary order records retain their original envelope.
The SQL schema grants receipt reads to both runtime roles and correction writes
only to the writer. IIS uses the same parameter-bound SQL resources.

The Gateway sends catalog and receipt GETs to the read tier and write POSTs to the
write tier. Health, status and metrics remain on their operational listeners.
The research API's transport and application access controls belong to its deployment
boundary; an end-user rollout supplies the relevant ingress authorization policy.
