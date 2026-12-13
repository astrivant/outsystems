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
