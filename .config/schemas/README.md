# Kubernetes schema sources

<!-- toc:start -->
**Table of contents**

- [Kubernetes schema sources](#kubernetes-schema-sources)
<!-- toc:end -->

`policy.json` owns the GKE release channel, three-minor coverage and metadata
refresh interval. It contains project settings only. Third-party schema bodies,
licenses and sparse Git checkouts stay in the ignored `.cache/schemas/` tree.
The chart's `helm/outsystems/values.schema.json` remains beside its values because
Helm discovers that first-party input contract by filename.

From the repository root, after `poetry sync`:

```bash
poetry run python -m scripts.schemas resolve
poetry run python -m scripts.schemas show
poetry run python -m scripts.check helm
```

`resolve` reads Google's official channel feed and freezes the newest available
patch/build for each of its newest three stable minors, together with one exact
upstream schema commit. Fresh observations can be reused for the configured
interval; `resolve --force` explicitly renews them. `show` reads the fresh manifest
without network access or cache changes.

`prepare --kubernetes-version X.Y.Z` fetches only the selected strict schema
subtree through Hypothesis Helm's sparse-checkout interface. Every cached file is
checked against its frozen upstream Git object. Original upstream licensing stays
beside that checkout. Revision-isolated caches keep property workers on the same
source commit even when another run refreshes metadata.

CI resolves once, then sends the same manifest to three parallel compatibility
jobs. Each job checks chart properties and all compiled CRD definitions using its
exact Kubernetes patch. That patch controls Helm capabilities as well as schema
selection. The official apiextensions OpenAPI source supplies the
CRD root omitted by the standalone catalog; its separate Kubernetes commit and
content digests are frozen in the same manifest. Source, documentation and Terraform gates start
independently. Reports retain GKE build, upstream patch, observation epoch, feed
digest, source commit, schema tree and JUnit outcomes as one-day CI artifacts.

These checks establish rendered-resource schema compatibility. The Google feed
records published availability; the deployment admission step checks availability
in the target GKE location, alongside Windows networking and live SQL behavior.

Sources: [GKE Regular feed](https://docs.cloud.google.com/feeds/gke-regular-channel-release-notes.xml),
[GKE version selection](https://docs.cloud.google.com/kubernetes-engine/versioning),
[upstream schema repository](https://github.com/yannh/kubernetes-json-schema).
