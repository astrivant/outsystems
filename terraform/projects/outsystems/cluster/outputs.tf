output "cluster_name" {
  description = "Created cluster identity for the separately admitted platform phase."
  value       = module.cluster.cluster_name
  sensitive   = true
}

output "endpoint" {
  description = "IAM-authenticated DNS control-plane endpoint with IP endpoints disabled."
  value       = module.cluster.endpoint
  sensitive   = true
}

output "pool_contract" {
  description = "Non-sensitive independent role capacities for plan review."
  value       = module.cluster.pool_contract
}
