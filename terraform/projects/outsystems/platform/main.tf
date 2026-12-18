# Consume the existing cluster through its own provider API rather than sharing cluster state.
data "google_container_cluster" "outsystems" {
  count    = var.enabled ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = var.cluster_name
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# DNS uses public certificate trust; the native ADC plugin refreshes credentials in memory.
provider "helm" {
  kubernetes = {
    host = var.enabled ? "https://${data.google_container_cluster.outsystems[0].control_plane_endpoints_config[0].dns_endpoint_config[0].endpoint}" : null
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "gke-gcloud-auth-plugin"
      args        = ["--use_application_default_credentials"]
    }
  }
}

module "platform" {
  source              = "../../../modules/platform"
  enabled             = var.enabled
  phase               = var.phase
  namespace           = var.namespace
  release_names       = var.release_names
  chart_path          = abspath("${path.root}/../../../../helm/outsystems")
  crd_bundle_path     = var.crd_bundle_path
  crd_manifest_sha256 = var.crd_manifest_sha256
  crd_bundle_sha256   = var.crd_bundle_sha256
  controller_profile  = abspath("${path.root}/../../../../helm/outsystems/references/values-controllers.yaml")
  controllers         = var.controllers
  controller_values   = var.controller_values
  workload_values     = concat(var.workload_values, var.enabled && var.backups_enabled ? [yamlencode(module.backups.workload_values)] : [])
}

# Resolve the same leaf Helm uses after layered values, preserving the selected SQL namespace.
locals {
  sql_namespaces = [for document in var.workload_values : yamldecode(document).namespaces.sql if can(yamldecode(document).namespaces.sql)]
  sql_namespace  = length(local.sql_namespaces) > 0 ? local.sql_namespaces[length(local.sql_namespaces) - 1] : "sql-data"
}

module "backups" {
  source        = "../../../modules/backups"
  enabled       = var.enabled && var.backups_enabled
  project_id    = var.project_id
  location      = var.region
  namespace     = local.sql_namespace
  configuration = var.backup_configuration
}
