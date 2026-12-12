output "pool_contract" {
  description = "Independent role, OS, capacity type and total autoscaler bounds."
  value       = local.pools
}

output "cluster_name" {
  description = "Created cluster name for the separate platform phase."
  value       = var.enabled ? google_container_cluster.lab[0].name : null
}

output "endpoint" {
  description = "Private control-plane endpoint, supplied to an authorized platform runner."
  value       = var.enabled ? google_container_cluster.lab[0].endpoint : null
  sensitive   = true
}
