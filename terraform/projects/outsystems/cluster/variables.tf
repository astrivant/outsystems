# Generated from terraform/modules/cluster/variables.tf by scripts/refresh-roots.py.
variable "enabled" {
  description = "Create the separately approved outsystems resources."
  type        = bool
  default     = false
}

variable "project_id" {
  description = "Foundation-owned project identifier, supplied through protected configuration."
  type        = string
  sensitive   = true
}

variable "region" {
  description = "Approved regional control-plane location."
  type        = string
}

variable "zones" {
  description = "Approved zones; the first is the deployment's initial placement zone."
  type        = list(string)
  validation {
    condition     = length(var.zones) >= 1 && length(distinct(var.zones)) == length(var.zones)
    error_message = "Supply distinct approved zones."
  }
}

variable "name" {
  description = "Operator-selected cluster name."
  type        = string
}

variable "network" {
  description = "Existing Shared VPC network self link."
  type        = string
  sensitive   = true
}

variable "subnetwork" {
  description = "Existing application subnet self link."
  type        = string
  sensitive   = true
}

variable "pod_range" {
  description = "Approved application Pod secondary range name."
  type        = string
}

variable "service_range" {
  description = "Approved Service secondary range name."
  type        = string
}

variable "master_ipv4_cidr" {
  description = "Approved nonoverlapping private control-plane range."
  type        = string
}

variable "authorized_networks" {
  description = "Explicit administration CIDRs; the API endpoint remains private."
  type        = map(string)
  default     = {}
}

variable "node_service_accounts" {
  description = "Foundation-provisioned Linux and Windows pull-only node identities."
  type = object({
    linux   = string
    windows = string
  })
  sensitive = true
}

variable "kubernetes_version" {
  description = "Exact reviewed GKE build from the selected region's supported versions."
  type        = string
}

variable "windows_node_version" {
  description = "Exact GKE Windows build validated with the pinned LTSC 2022 image."
  type        = string
}

variable "release_channel" {
  description = "Approved GKE channel."
  type        = string
  default     = "REGULAR"
  validation {
    condition     = contains(["REGULAR", "STABLE"], var.release_channel)
    error_message = "Select REGULAR or STABLE."
  }
}

variable "sql_os" {
  description = "SQL backend OS; Windows is an explicitly licensed synthetic outsystems profile."
  type        = string
  default     = "linux"
  validation {
    condition     = contains(["linux", "windows"], var.sql_os)
    error_message = "Select one SQL backend OS."
  }
}

variable "readers_enabled" {
  description = "Provision independent reader capacity after replica membership is configured."
  type        = bool
  default     = false
}

variable "pool_bounds" {
  description = "Independent per-pool total autoscaler bounds; defaults come from the reviewed role catalog."
  type = map(object({
    min = number
    max = number
  }))
  default = {}
  validation {
    condition = alltrue([for bounds in values(var.pool_bounds) :
      bounds.min >= 0 && bounds.max >= bounds.min && bounds.max <= 12 && floor(bounds.min) == bounds.min && floor(bounds.max) == bounds.max
    ])
    error_message = "Each total pool bound requires integer 0 <= min <= max <= 12."
  }
}

variable "generator_network" {
  description = "Separately approved generator subnet and ranges; null keeps load pools absent."
  type = object({
    subnetwork = string
    pod_range  = string
  })
  default   = null
  sensitive = true
}

variable "labels" {
  description = "Non-sensitive service/environment cost labels."
  type        = map(string)
  default = {
    service     = "outsystems"
    environment = "dev"
  }
}

variable "generator_enabled" {
  description = "Admit the independently approved generator role without deriving resource keys from secret values."
  type        = bool
  default     = false
}

variable "network_tag_prefix" {
  description = "Foundation-delivered logical prefix binding role nodes to shared firewall rules."
  type        = string
  default     = "outsystems"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,42}$", var.network_tag_prefix))
    error_message = "Supply a lowercase logical network tag prefix with at most 43 characters."
  }
}
