variable "enabled" {
  description = "Admit creation of the dedicated recovery bucket and keyless identities."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "Foundation-owned workload project supplied through protected configuration."
  type        = string
  sensitive   = true
}

variable "location" {
  description = "Storage location selected with the existing workload region."
  type        = string
}

variable "namespace" {
  description = "SQL namespace used by both Kubernetes recovery identities."
  type        = string
  default     = "sql-data"
}

variable "configuration" {
  description = "Independent archive naming, object prefix and Kubernetes identity references."
  type = object({
    bucket_name             = optional(string)
    prefix                  = optional(string, "database")
    dumper_service_account  = optional(string, "sql-backup")
    restore_service_account = optional(string, "sql-restore")
    identity_prefix         = optional(string, "outsystems")
  })
  default   = {}
  sensitive = true
  validation {
    condition = (
      can(regex("^[A-Za-z0-9][A-Za-z0-9/_-]{0,180}$", var.configuration.prefix))
      && !strcontains(var.configuration.prefix, "..")
      && !endswith(var.configuration.prefix, "/")
    )
    error_message = "Use an isolated object prefix with a leading alphanumeric and an ordinary final segment."
  }
}
