variable "project_id" {
  description = "Foundation-owned workload project identity from protected configuration."
  type        = string
  sensitive   = true
}

variable "region" {
  description = "Existing regional GKE location."
  type        = string
}

variable "cluster_name" {
  description = "Existing workload cluster selected from its verified cluster root."
  type        = string
}

variable "backups_enabled" {
  description = "Provision the dedicated recovery bucket and keyless identities alongside the approved platform."
  type        = bool
  default     = true
}

variable "backup_configuration" {
  description = "Private archive naming and identity overrides; existing backend state storage remains independently owned."
  type = object({
    bucket_name             = optional(string)
    prefix                  = optional(string, "database")
    dumper_service_account  = optional(string, "sql-backup")
    restore_service_account = optional(string, "sql-restore")
    identity_prefix         = optional(string, "outsystems")
    existing_identities = optional(object({
      dumper  = string
      restore = string
    }))
  })
  default   = {}
  sensitive = true
}
