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
    existing_identities = optional(object({
      dumper  = string
      restore = string
    }))
  })
  default   = {}
  sensitive = true
  validation {
    condition = var.configuration.existing_identities == null ? true : (
      endswith(var.configuration.existing_identities.dumper, "@${var.project_id}.iam.gserviceaccount.com")
      && endswith(var.configuration.existing_identities.restore, "@${var.project_id}.iam.gserviceaccount.com")
      && var.configuration.existing_identities.dumper != var.configuration.existing_identities.restore
    )
    error_message = "Existing recovery identities require two distinct service accounts in the selected workload project."
  }
  validation {
    condition = (
      can(regex("^[A-Za-z0-9][A-Za-z0-9/_-]{0,180}$", var.configuration.prefix))
      && !strcontains(var.configuration.prefix, "..")
      && !endswith(var.configuration.prefix, "/")
    )
    error_message = "Use an isolated object prefix with a leading alphanumeric and an ordinary final segment."
  }
}
