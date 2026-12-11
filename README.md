# Relay Supply

A fictional electronics storefront and inventory demo for the OutSystems interview lab. No payments, sign-in, personal data, or real products. The storefront can search and filter three devices and place a mock order for one unit. The retailer view adds five units to the same stock. Both views use the same browser-local demo state by default.

## Run locally

```bash
npm ci
npm test
npm run dev
```

Use Node 24 (Node 22.12 or newer works). `npm run build` produces `dist/`, ready to copy to the root of an IIS website. `Dockerfile.windows` is the proposed image assembly step on a compatible Windows runner; the Windows image and GKE deployment are not part of this PR.

## Optional API mode

`VITE_DEMO_MODE=api npm run build` switches to same-origin API calls and never falls back to browser-local writes. It expects `GET /demo/read/items` with `{items: [...]}` using the catalog fields in `src/model.mjs`, and `POST /demo/write/orders` / `POST /demo/write/stock-adjustments` with the requested item and quantity/delta. Both write calls expect the committed `{stock: n}`. The write calls send an `Idempotency-Key`. The lab gateway and APIs must enforce authentication, read/write routing and retailer authorization; the client toggle is not a security boundary. No backend is included here.
