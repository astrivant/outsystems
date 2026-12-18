locals {
  controllers_enabled  = var.enabled && contains(["controllers", "workloads"], var.phase)
  workloads_enabled    = var.enabled && var.phase == "workloads"
  chart_defaults       = yamldecode(file("${var.chart_path}/values.yaml"))
  controller_documents = concat([yamldecode(file(var.controller_profile))], [for value in var.controller_values : yamldecode(value)])
  workload_documents   = [for value in var.workload_values : yamldecode(value)]
  namespace_values = merge(concat(
    [local.chart_defaults.namespaces],
    [for document in local.controller_documents : try(document.namespaces, {})],
    [for document in local.workload_documents : try(document.namespaces, {})],
  )...)
  namespace_network = merge(concat(
    [local.chart_defaults.network],
    [for document in local.controller_documents : try(document.network, {})],
    [for document in local.workload_documents : try(document.network, {})],
  )...)
  namespace_load = merge(concat(
    [local.chart_defaults.load],
    [for document in local.controller_documents : try(document.load, {})],
    [for document in local.workload_documents : try(document.load, {})],
  )...)
  include_generator_namespace = local.namespace_values.includeGenerator || local.namespace_load.enabled
  bundle                      = try(jsondecode(file("${var.crd_bundle_path}/bundle.json")), {})
  crd_charts                  = var.enabled ? try({ for part in local.bundle.charts : part.name => part }, {}) : {}
}

# One module owns the inventory; each definition has a bounded independent Helm release.
resource "terraform_data" "bundle" {
  count = var.enabled ? 1 : 0
  input = { manifest = var.crd_manifest_sha256, bundle = var.crd_bundle_sha256 }
  lifecycle {
    precondition {
      condition     = try(filesha256("${var.crd_bundle_path}/bundle.json"), "") == var.crd_bundle_sha256
      error_message = "Supply the independently compiled complete bundle receipt digest."
    }
    precondition {
      condition = try(
        local.bundle.version == 1
        && toset(fileset(var.crd_bundle_path, "**")) == setunion(toset(keys(local.bundle.artifacts)), toset(["bundle.json"]))
        && alltrue([for path, identity in local.bundle.artifacts :
          can(regex("^[A-Za-z0-9_./-]+$", path))
          && !startswith(path, "/")
          && !contains(split("/", path), "..")
          && can(regex("^[a-f0-9]{64}$", identity))
          && try(filesha256("${var.crd_bundle_path}/${path}"), "") == identity
        ]),
        false,
      )
      error_message = "Every bundle artifact must match its checked digest and exact complete file inventory."
    }
    precondition {
      condition     = try(filesha256("${var.crd_bundle_path}/files/crds.yaml"), "") == var.crd_manifest_sha256
      error_message = "Rebuild the locked CRD bundle and supply its exact aggregate manifest digest."
    }
    precondition {
      condition = try(
        local.bundle.namespace == var.namespace
        && local.bundle.controller_release == var.release_names.controllers
        && local.bundle.manifest_sha256 == var.crd_manifest_sha256
        && length(local.crd_charts) > 0,
        false,
      )
      error_message = "The CRD receipt must bind the namespace, controller release and complete definition inventory."
    }
    precondition {
      condition = alltrue([for part in values(local.crd_charts) : try(
        can(regex("^charts/[a-f0-9]{64}$", part.directory))
        && can(regex("^[a-f0-9]{24}$", part.suffix))
        && filesha256("${var.crd_bundle_path}/${part.directory}/files/crds.yaml") == part.manifest_sha256,
        false,
      )])
      error_message = "Every compiled chart must retain its checked identity and exact definition bytes."
    }
  }
}

resource "helm_release" "crds" {
  for_each         = local.crd_charts
  name             = "${var.release_names.crds}-${each.value.suffix}"
  namespace        = var.namespace
  create_namespace = true
  chart            = "${var.crd_bundle_path}/${each.value.directory}"
  skip_crds        = true
  wait             = true
  timeout          = 600
  max_history      = 3
  depends_on       = [terraform_data.bundle]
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
    backing   = { enabled = false }
    # Namespaces precede watched-namespace Roles and retain one Helm owner through every phase.
    namespaces = merge(local.namespace_values, { includeGenerator = local.include_generator_namespace })
    network    = { generatorNamespace = local.namespace_network.generatorNamespace }
    load       = { enabled = false }
    keda = {
      enabled = var.controllers.keda
      crds    = { install = false }
    }
    external-secrets = {
      enabled     = var.controllers.external_secrets
      installCRDs = false
    }
    strimzi-kafka-operator = { enabled = var.controllers.kafka, watchNamespaces = [local.namespace_values.iis] }
    dragonfly-operator     = { enabled = var.controllers.cache, crds = { install = false }, watchNamespaces = local.namespace_values.iis }
    sealed-secrets         = { enabled = var.controllers.sealed_secrets }
    kube-prometheus-stack  = { enabled = false, crds = { enabled = false } }
  })])
  depends_on = [terraform_data.bundle, helm_release.crds]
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
    network                = { generatorNamespace = local.namespace_network.generatorNamespace }
    namespaces             = merge(local.namespace_values, { create = false, includeGenerator = local.include_generator_namespace })
    backing                = { controllerNamespace = var.namespace }
    workloads              = { enabled = true }
    keda                   = { enabled = false, crds = { install = false } }
    external-secrets       = { enabled = false, installCRDs = false }
    strimzi-kafka-operator = { enabled = false }
    dragonfly-operator     = { enabled = false, crds = { install = false } }
    sealed-secrets         = { enabled = false }
    kube-prometheus-stack  = { enabled = false, crds = { enabled = false } }
  })])
  lifecycle {
    precondition {
      condition     = length(var.workload_values) > 0
      error_message = "Supply reviewed workload values with immutable images and runtime secret references."
    }
  }
  depends_on = [helm_release.controllers]
}
