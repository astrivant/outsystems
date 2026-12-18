locals {
  instances = var.enabled ? {
    lifetime   = { role = "lifetime", zone = var.zones[0] }
    controller = { role = "controller", zone = var.zones[0] }
    iis-a      = { role = "iis", zone = var.zones[0] }
    iis-b      = { role = "iis", zone = var.zones[1] }
  } : {}
}

resource "google_artifact_registry_repository" "o11" {
  count         = var.enabled ? 1 : 0
  project       = var.project_id
  location      = var.region
  repository_id = "outsystems-o11"
  description   = "Reviewed Windows images built from licensed O11 application bundles"
  format        = "DOCKER"

  docker_config {
    immutable_tags = true
  }
}

resource "google_compute_instance" "o11" {
  for_each            = local.instances
  project             = var.project_id
  zone                = each.value.zone
  name                = "outsystems-o11-${each.key}"
  machine_type        = var.machine_type
  deletion_protection = true
  tags                = ["outsystems-o11", "outsystems-o11-${each.value.role}"]

  boot_disk {
    initialize_params {
      image = var.windows_image
      size  = 100
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = var.subnetwork
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  metadata = {
    block-project-ssh-keys = "TRUE"
  }

  lifecycle {
    precondition {
      condition     = alltrue([for zone in var.zones : startswith(zone, "${var.region}-")])
      error_message = "Select two zones in the supplied region."
    }
  }
}

output "registry_image_prefix" {
  description = "Image repository prefix; IAM and image publication are separate actions."
  value       = var.enabled ? "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.o11[0].repository_id}" : null
}

output "private_hosts" {
  description = "Static O11 server inventory for a separate licensed install."
  value       = { for name, vm in google_compute_instance.o11 : name => { address = vm.network_interface[0].network_ip, zone = vm.zone } }
}
