# Relay Supply

A fictional electronics storefront and inventory demo for the OutSystems interview lab. No payments, sign-in, personal data, or real products. The storefront can search and filter three devices and place a mock order for one unit. The retailer view adds five units to the same stock. Both views use the same browser-local demo state by default.

## Run locally

```bash
npm ci
npm test
npm run dev
```

Use Node 24 (Node 22.12 or newer works). `npm run build` produces `dist/`. The same static files go to GitHub Pages, nginx, and IIS. No backend or GKE deployment is part of this PR.

## Inspect the simulated requests

In the browser console, filter for `[Relay trace]`. Opening the catalog or retailer view logs `GET /demo/read/items` routed to `iis-read` / `win-iis-read-od`. Confirming an order logs `POST /demo/write/orders`; restocking logs `POST /demo/write/stock-adjustments`. Both mutations show `iis-write` / `win-iis-write-od`. The log shows the URL, intended public Gateway path, Service, and node pool. These are design targets, not observed infrastructure.

The demo does not send these API requests. Inventory and the latest 100 request traces live in browser local storage; the trace key is `relay-supply-request-log-v1`. No credentials, headers, or request bodies are logged. There is no backend or IIS/GKE dependency when running on GitHub Pages.

## Build targets

- `Dockerfile.linux`: serves a prebuilt `dist/` with nginx on Linux.
- `Dockerfile.windows`: serves the identical artifact with IIS on a Windows Server 2022 container host. The CI probes the IIS process inside the container, without depending on Windows host/guest port forwarding.
- CI runs both container builds and verifies the index, a bundled JS asset, and the logo. Only the static build is passed between jobs in a one-day CI artifact. Neither container image is pushed or uploaded, and no private-registry credentials are used.
- A verified push to `main` publishes only the static development site to the existing GitHub Pages site. Set Pages Source to GitHub Actions and keep the custom domain in the repo's Pages settings. PRs do not deploy; container build smoke jobs are independent of Pages publishing.
