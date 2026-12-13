# Linux nginx storefront

<!-- toc:start -->
**Table of contents**

- [Build and run](#build-and-run)
- [Runtime configuration](#runtime-configuration)
<!-- toc:end -->

This image serves the built storefront and its simulated runtime configuration.
Tini owns PID 1; nginx runs as its dedicated user on container port 8080. The
Dockerfile retains the pinned base image and package versions used by native CI.

## Build and run

Prerequisites: the repository's Node environment and a running Linux Docker
engine. Run these commands from the repository root, including on macOS:

```bash
npm ci
npm run build
docker build --file services/nginx/Dockerfile --tag relay-demo:nginx .
npm run test:nginx
```

The smoke test creates a disposable container, checks the index, JavaScript,
logo and simulated runtime, then removes the container. `--debug` enables bounded
step diagnostics:

```bash
npm run test:nginx -- --image relay-demo:nginx --debug
```

For a foreground preview:

```bash
docker run --rm --name relay-nginx --publish 127.0.0.1:8080:8080 relay-demo:nginx
```

Open `http://127.0.0.1:8080`. Stop the foreground container with Ctrl-C. To select
another interface, change the publish address; the smoke test exposes the same
choice through `--bind-address`.

## Runtime configuration

| Input | Purpose | Default and location |
| --- | --- | --- |
| Published host address/port | Select the local listener | Docker `--publish`, example `127.0.0.1:8080:8080` |
| Container listener | Serve static HTTP | Port 8080 in `default.conf` |
| Frontend mode | Keep inventory in the browser | `pkg/frontend/static/runtime.json`, copied into `dist/` by Vite |
| Process lifecycle | Forward stop signals and reap children | Tini entrypoint in `Dockerfile` |

The simulated mode performs inventory updates in the browser. The Windows service
and Helm deployment provide the live SQL-backed routes.
