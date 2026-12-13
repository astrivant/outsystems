# Delivery acceptance

<!-- toc:start -->
**Table of contents**

- [Admission sequence](#admission-sequence)
- [Publication hold](#publication-hold)
- [Pending implementation and live evidence](#pending-implementation-and-live-evidence)
- [Kubernetes compatibility](#kubernetes-compatibility)
- [Windows runner readiness](#windows-runner-readiness)
<!-- toc:end -->

The maintained branch adds the workload-owned GKE module, independent role pools,
scoped Cloud delivery contract, IIS read/write surrogate and modular Helm chart.
The existing Pages deployment retains its simulated inventory.

## Admission sequence

1. Validate and review the Cloud foundation and workload source.
2. Review the paid foundation plan, outsystems node floors and upper bounds.
3. Deploy the approved Cloud foundation, then reconcile the consumer environment.
4. Verify project-scoped signing keys and registry push/pull permission boundaries.
5. Publish immutable, signed native images from the accepted version tag.
6. Apply the reviewed workload cluster and platform plans.
7. Complete SQL, DNS, networking, scaling and load acceptance, then change the endpoint.

## Publication hold

`release.yml` verifies tag signatures and runs the frontend and infrastructure
gates. Its explicit `signing-admission` job currently holds registry publication
before federation or uploads. Complete managed signing-generation enrollment,
artifact signatures and independent verification before removing that hold.
The protected foundation configuration alone grants the registry route; it carries
zero signing keys.

## Pending implementation and live evidence

The platform root now models ordered CRD, controller and workload releases.
The [versioned CRD/schema compiler](crd-bootstrap.md) now supplies source-bound
bootstrap charts and native validation. Remaining source work includes the bounded
HTTPS load generator, complete
monitoring/rightsizing rules, signing-key delivery and image attestations, and
protected plan/apply entrypoints. These items gate the paid rollout.

The optional readable SQL replica also requires a configured replication topology,
its own persistent storage and lag/readiness verification. Merely adding a reader
node supplies compute capacity; it leaves SQL replication as a separate operation.
Windows SQL remains an explicitly licensed alternative profile.

Native Windows CI executes compilation and twenty browser/IIS/SQL acceptance cases
through the [owned SQL Express fixture](../tests/e2e/iis/README.md). Mixed-OS SQL
networking and the deployed Gateway require the cluster test environment. Registry federation and repository permissions require
the deployed Cloud foundation. Local source and mock tests establish their checked
contracts, while these live acceptance steps establish runtime behavior.

## Kubernetes compatibility

The [schema-source policy](../.config/schemas/README.md) selects the latest patch
in each of the latest three published GKE minor versions for its configured
release channel. CI freezes one public metadata observation and upstream schema
revision before its chart matrix starts. Third-party schemas stay cache-only;
the source repository retains policy and retrieval code.

Each coordinate runs strict chart properties, all 42 CRD definitions and the
negative resource-schema cases. Native cluster admission, regional rollout and
mixed-OS behavior remain live deployment acceptance steps.

## Windows runner readiness

Service image definitions live under `services/iis/Dockerfile` and
`services/nginx/Dockerfile`; both builds use the repository root context.
Native smoke probes live under `tests/services/`, and browser configuration lives
under `tests/e2e/`. The [test index](../tests/README.md) documents their commands.

Both native IIS verification and private image publication call
`scripts/ci/Start-WindowsDocker.ps1` before building. The script starts the existing
Docker service when stopped, waits for Running, then probes the Windows Docker
API with bounded backoff. The step has its own two-minute limit. Missing services,
a different container OS and exhausted probes fail the job before publication.

This follows the [runner-image maintainers' remedy for the Windows boot race](https://github.com/actions/runner-images/issues/13729).
The failed [Windows job](https://github.com/astrivant/outsystems/actions/runs/49027296124)
reported a missing Docker named pipe before the image build began.
