# Relay Supply

A fictional electronics storefront and inventory demo for the OutSystems interview lab. No payments, sign-in, personal data, or real products. The storefront can search and filter three devices and place a mock order for one unit. The retailer view adds five units to the same stock. Both views use the same browser-local demo state by default.

## Run locally

```bash
npm ci
npm test
npm run dev
```

Use Node 24 (Node 22.12 or newer works). `npm run build` produces `dist/`, ready to copy to the root of an IIS website. `Dockerfile.windows` is the proposed image assembly step on a compatible Windows runner; the Windows image and GKE deployment are not part of this PR.

## Inspect the simulated requests

In the browser console, filter for `[Relay trace]`. Opening the catalog or retailer view logs `GET /demo/read/items` routed to `iis-read` / `win-iis-read-od`. Confirming an order logs `POST /demo/write/orders`; restocking logs `POST /demo/write/stock-adjustments`. Both mutations show `iis-write` / `win-iis-write-od`. The log shows the URL, intended public Gateway path, Service, and node pool. These are design targets, not observed infrastructure.

The demo does not send these API requests. Inventory and the latest 100 request traces live in browser local storage; the trace key is `relay-supply-request-log-v1`. No credentials, headers, or request bodies are logged. There is no backend or IIS/GKE dependency when running on GitHub Pages.
