# Cloud owns project, IAM, Shared VPC, NAT and registry access; this state owns GKE.
module "cluster" {
  source                = "../../../modules/lab-cluster"
  enabled               = var.enabled
  project_id            = var.project_id
  region                = var.region
  zones                 = var.zones
  name                  = var.name
  network               = var.network
  subnetwork            = var.subnetwork
  pod_range             = var.pod_range
  service_range         = var.service_range
  master_ipv4_cidr      = var.master_ipv4_cidr
  authorized_networks   = var.authorized_networks
  node_service_accounts = var.node_service_accounts
  kubernetes_version    = var.kubernetes_version
  windows_node_version  = var.windows_node_version
  release_channel       = var.release_channel
  sql_os                = var.sql_os
  readers_enabled       = var.readers_enabled
  pool_bounds           = var.pool_bounds
  generator_network     = var.generator_network
  labels                = var.labels
  generator_enabled     = var.generator_enabled
  network_tag_prefix    = var.network_tag_prefix
}
