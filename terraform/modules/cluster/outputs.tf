output "pool_contract" {
  description = "Independent role, OS, capacity type and total autoscaler bounds."
  value       = local.pools
}

output "cluster_name" {
  description = "Created cluster name for the separate platform phase."
  value       = var.enabled ? google_container_cluster.outsystems[0].name : null
}

output "endpoint" {
  description = "IAM-authenticated DNS endpoint, supplied to the separate platform phase."
  value       = var.enabled ? google_container_cluster.outsystems[0].control_plane_endpoints_config[0].dns_endpoint_config[0].endpoint : null
  sensitive   = true
}
