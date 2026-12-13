# Service images

<!-- toc:start -->
**Table of contents**

- [Build inputs and ownership](#build-inputs-and-ownership)
- [Validation and delivery](#validation-and-delivery)
<!-- toc:end -->

The service directories own image definitions, startup code and operating guides.
Each image builds from the repository root so the Docker context contains the
shared frontend output and the selected service's files.

| Service | Image definition | Runtime responsibility | Build and test host |
| --- | --- | --- | --- |
| [IIS](iis/README.md) | `iis/Dockerfile` | Storefront plus separately configured read/write APIs | Windows Docker, LTSC 2022 |
| [nginx](nginx/README.md) | `nginx/Dockerfile` | Lightweight static storefront with simulated inventory | Linux Docker, including a Mac's Linux engine |
| [Queued runtime](api/README.md) | `api/Dockerfile` | Kafka admission, cached reads and durable collectors | Linux/amd64 Docker |
| [Recovery](backup/README.md) | `backup/Dockerfile` | Full/log archive publication and confirmed restore | Linux Docker |
| [Load runner](load/README.md) | `load/Dockerfile` | Bounded manual scaling and pressure studies | Linux/amd64 Docker |
| SQL Server | [Helm workload](../helm/outsystems/templates/sql/statefulset.yaml) | Persistent single writer and scoped application logins | The approved GKE deployment |

## Build inputs and ownership

Run `npm ci` and `npm run build` before the IIS or nginx Docker builds. The root
`.dockerignore` admits `dist/` and the required service inputs. Browser reports,
test scripts, provider caches, credentials and Terraform state stay outside the
image context.

The Linux image runs as its dedicated nginx user with Tini as PID 1. The Windows
image configures IIS through its owned startup script; its read/write behavior
comes from runtime configuration. The SQL image remains the pinned upstream image
selected by the chart.

## Validation and delivery

The executable smoke probes live under [`tests/services/`](../tests/README.md).
The GitHub frontend workflow builds each service through its new Dockerfile path
and executes the appropriate native probe. The protected image-release workflow
uses those same paths and retains its signing and environment admission gates.
