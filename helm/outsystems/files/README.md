# Chart runtime files

These files keep experimental workloads and observability contracts in the same
versioned chart as the services they describe.

<!-- toc:start -->
**Table of contents**

- [Inputs and generated outputs](#inputs-and-generated-outputs)
- [Execute and interpret](#execute-and-interpret)
<!-- toc:end -->

## Inputs and generated outputs

| Path | Owner and purpose |
| --- | --- |
| `load/*.json` | Source profiles: explicit question, finite phases, strong/weak geometry and acceptance bounds |
| `dashboards/*.json` | Generated Grafana scaling, node-group/service and traffic-latency views |
| `recording-rules.yaml` | Generated Prometheus coverage and cross-OS resource joins |
| `service-inventory.json` | Generated delivery status, Terraform node groups and profile requirements |
| `observability-provenance.json` | Source/output digests for deterministic refresh checks |
| `crd-provenance.json` | Existing pinned custom-resource definition provenance |

Refresh observability from the repository root with
`poetry run python -m scripts.observability --write --native`. Ordinary checks omit
`--write` and fail on stale output. The CLI validates every profile through the actual
load-runner model and every query through the official pinned validator.

## Execute and interpret

The [study guide](../../../docs/load-studies.md) documents matched trials, manual Job
configuration, private input delivery, report retention and measurement scope.
`load.enabled` is an explicit manual admission switch. Strong/weak studies verify
observed capacity before including a point in accepted efficiency comparisons.
