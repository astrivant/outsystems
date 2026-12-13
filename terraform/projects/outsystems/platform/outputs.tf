output "release_frontier" {
  description = "Installed phase names from the platform release dependency graph."
  value       = module.platform.release_frontier
}

output "backup_workload_values" {
  description = "Dedicated recovery bucket and publisher identity; keep this output in protected configuration."
  value       = module.backups.workload_values
  sensitive   = true
}

output "restore_values" {
  description = "Read-only archive identity for the separately installed restore chart."
  value       = module.backups.restore_values
  sensitive   = true
}
