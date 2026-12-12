output "cluster_name" {
  description = "Workload-owned cluster name for the platform phase."
  value       = module.cluster.cluster_name
}
output "pool_contract" {
  description = "Independent reader, writer and application pool limits."
  value       = module.cluster.pool_contract
}
