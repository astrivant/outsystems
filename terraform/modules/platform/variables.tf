variable "enabled" {
  description = "Admit the separately approved platform deployment."
  type        = bool
  default     = false
}

variable "phase" {
  description = "Ordered deployment frontier: crds, controllers, or workloads."
  type        = string
  default     = "controllers"
  validation {
    condition     = contains(["crds", "controllers", "workloads"], var.phase)
    error_message = "Choose crds, controllers or workloads."
  }
}

variable "namespace" {
  description = "Dedicated Linux core controller namespace."
  type        = string
  default     = "platform-system"
  validation {
    condition     = length(var.namespace) <= 63 && can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", var.namespace))
    error_message = "Select a DNS-label Kubernetes namespace of at most 63 characters."
  }
}

variable "chart_path" {
  description = "Restored local workload chart with its committed dependency lock."
  type        = string
}

variable "crd_bundle_path" {
  description = "Locally compiled per-definition CRD charts, checked against the source lock."
  type        = string
}

variable "crd_manifest_sha256" {
  description = "Expected lowercase SHA-256 of the compiled files/crds.yaml."
  type        = string
  default     = ""
  validation {
    condition     = !var.enabled || can(regex("^[0-9a-f]{64}$", var.crd_manifest_sha256))
    error_message = "An enabled platform requires the independently compiled CRD manifest digest."
  }
}

variable "crd_bundle_sha256" {
  description = "Independently compiled SHA-256 of bundle.json, binding every chart, schema and notice byte."
  type        = string
  default     = ""
  validation {
    condition     = !var.enabled || can(regex("^[0-9a-f]{64}$", var.crd_bundle_sha256))
    error_message = "An enabled platform requires the independently compiled complete bundle digest."
  }
}

variable "controller_profile" {
  description = "Reviewed core-placement values file supplied by the workload chart."
  type        = string
}

variable "controllers" {
  description = "Independent upstream controller admission switches."
  type = object({
    keda             = optional(bool, true)
    external_secrets = optional(bool, true)
    sealed_secrets   = optional(bool, true)
    kafka            = optional(bool, false)
    cache            = optional(bool, false)
  })
  default = {}
}

variable "controller_values" {
  description = "Additional controller configuration as YAML; include references rather than secret values."
  type        = list(string)
  default     = []
  sensitive   = true
}

variable "workload_values" {
  description = "Approved immutable images, listeners and secret references as YAML, retained in protected Terraform state."
  type        = list(string)
  default     = []
  sensitive   = true
}

variable "release_names" {
  description = "Separate Helm owners, including the controller name recorded by the CRD compiler."
  type = object({
    crds        = optional(string, "outsystems-crds")
    controllers = optional(string, "controllers")
    workloads   = optional(string, "application")
  })
  default = {}
  validation {
    condition = (
      length(var.release_names.crds) <= 28
      && can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", var.release_names.crds))
    )
    error_message = "The CRD release prefix reserves room for its 24-character definition suffix."
  }
}
