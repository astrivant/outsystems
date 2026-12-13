output "release_frontier" {
  description = "Ordered installed release names for status and reverse teardown."
  value = concat(
    values(helm_release.crds)[*].name,
    helm_release.controllers[*].name,
    helm_release.workloads[*].name,
  )
}
