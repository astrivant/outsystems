variable "enabled" {
  description = "Provision paid resources only after a separate reviewed plan."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "Existing OutSystems service project, not the Shared VPC host project."
  type        = string
}

variable "region" {
  description = "Existing workload region."
  type        = string
}

variable "zones" {
  description = "Two distinct approved availability zones."
  type        = list(string)
  validation {
    condition     = length(var.zones) == 2 && length(distinct(var.zones)) == 2
    error_message = "Supply exactly two distinct availability zones."
  }
}

variable "subnetwork" {
  description = "Existing approved private subnet self-link; no Cloud repository changes."
  type        = string
}

variable "windows_image" {
  description = "Explicit approved Windows Server image, not a rolling image family."
  type        = string
  validation {
    condition     = can(regex("(^|/)projects/[^/]+/global/images/[^/]+$", var.windows_image))
    error_message = "Supply an exact Compute Engine Windows image reference."
  }
}

variable "machine_type" {
  description = "Initial VM shape, to be confirmed during sizing."
  type        = string
  default     = "n2-standard-4"
}
