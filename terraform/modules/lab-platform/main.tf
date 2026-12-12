locals {
  controllers_enabled = var.enabled && contains(["controllers", "workloads"], var.phase)
  workloads_enabled   = var.enabled && var.phase == "workloads"
}

# One release owns every compiled CRD; child installers stay disabled in later releases.
resource "helm_release" "crds" {
  count            = var.enabled ? 1 : 0
  name             = var.release_names.crds
  namespace        = var.namespace
  create_namespace = true
  chart            = var.crd_chart_path
  skip_crds        = true
  wait             = true
  timeout          = 600
  max_history      = 3
  lifecycle {
    precondition {
      condition     = try(filesha256("${var.crd_chart_path}/files/crds.yaml"), "") == var.crd_manifest_sha256
      error_message = "Rebuild the locked CRD bundle and supply its exact manifest digest before platform planning."
    }
    precondition {
      condition = try(
        jsondecode(file("${var.crd_chart_path}/bundle.json")).namespace == var.namespace
        && jsondecode(file("${var.crd_chart_path}/bundle.json")).controller_release == var.release_names.controllers
        && jsondecode(file("${var.crd_chart_path}/bundle.json")).manifest_sha256 == var.crd_manifest_sha256,
        false,
      )
      error_message = "The CRD receipt must bind the current namespace, controller release and exact manifest."
    }
  }
}

# Helm waits for Established CRDs before installing admission and metrics controllers.
resource "helm_release" "controllers" {
  count            = local.controllers_enabled ? 1 : 0
  name             = var.release_names.controllers
  namespace        = var.namespace
  create_namespace = true
  chart            = var.chart_path
  skip_crds        = true
  atomic           = true
  wait             = true
  wait_for_jobs    = true
  timeout          = 900
  max_history      = 3
  values = concat([file(var.controller_profile)], var.controller_values, [yamlencode({
    workloads = { enabled = false }
    secrets   = { enabled = false }
    sql       = { enabled = false }
    gateway   = { enabled = false }
    keda = {
      enabled = var.controllers.keda
      crds    = { install = false }
    }
    external-secrets = {
      enabled     = var.controllers.external_secrets
      installCRDs = false
    }
    sealed-secrets        = { enabled = var.controllers.sealed_secrets }
    kube-prometheus-stack = { enabled = false, crds = { enabled = false } }
  })])
  depends_on = [helm_release.crds]
}

# Runtime references are rendered only after ready webhook and metrics Deployments.
resource "helm_release" "workloads" {
  count            = local.workloads_enabled ? 1 : 0
  name             = var.release_names.workloads
  namespace        = var.namespace
  create_namespace = true
  chart            = var.chart_path
  skip_crds        = true
  wait             = true
  wait_for_jobs    = true
  timeout          = 1200
  max_history      = 3
  values = concat(var.workload_values, [yamlencode({
    workloads             = { enabled = true }
    keda                  = { enabled = false, crds = { install = false } }
    external-secrets      = { enabled = false, installCRDs = false }
    sealed-secrets        = { enabled = false }
    kube-prometheus-stack = { enabled = false, crds = { enabled = false } }
  })])
  lifecycle {
    precondition {
      condition     = length(var.workload_values) > 0
      error_message = "Supply reviewed workload values with immutable images and runtime secret references."
    }
  }
  depends_on = [helm_release.controllers]
}
