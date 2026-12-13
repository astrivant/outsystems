locals {
  catalog = jsondecode(file("${path.module}/files/pools.json"))
  # SQL roles are mutually exclusive by OS; readers remain absent until admitted.
  pools = {
    for name, pool in local.catalog : name => merge(pool, try(var.pool_bounds[name], {}))
    if !contains(["sql-read", "sql-write", "load"], pool.class)
    || (contains(["sql-read", "sql-write"], pool.class) && pool.os == var.sql_os && (pool.class == "sql-write" || var.readers_enabled))
    || (pool.class == "load" && var.generator_enabled)
  }
}

resource "google_container_cluster" "outsystems" {
  count                    = var.enabled ? 1 : 0
  project                  = var.project_id
  name                     = var.name
  location                 = var.region
  node_locations           = var.zones
  min_master_version       = var.kubernetes_version
  network                  = var.network
  subnetwork               = var.subnetwork
  networking_mode          = "VPC_NATIVE"
  datapath_provider        = "ADVANCED_DATAPATH"
  remove_default_node_pool = true
  initial_node_count       = 1
  deletion_protection      = true
  enable_shielded_nodes    = true
  resource_labels          = var.labels
  release_channel {
    channel = var.release_channel
  }
  ip_allocation_policy {
    cluster_secondary_range_name  = var.pod_range
    services_secondary_range_name = var.service_range
    dynamic "additional_ip_ranges_config" {
      for_each = var.generator_enabled ? [var.generator_network] : []
      content {
        subnetwork           = additional_ip_ranges_config.value.subnetwork
        pod_ipv4_range_names = [additional_ip_ranges_config.value.pod_range]
      }
    }
  }
  control_plane_endpoints_config {
    dns_endpoint_config {
      allow_external_traffic    = true
      enable_k8s_tokens_via_dns = false
      enable_k8s_certs_via_dns  = false
    }
    ip_endpoints_config {
      enabled = false
    }
  }
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = true
    master_ipv4_cidr_block  = var.master_ipv4_cidr
  }
  master_authorized_networks_config {
    dynamic "cidr_blocks" {
      for_each = var.authorized_networks
      content {
        display_name = cidr_blocks.key
        cidr_block   = cidr_blocks.value
      }
    }
  }
  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }
  gateway_api_config {
    channel = "CHANNEL_STANDARD"
  }
  vertical_pod_autoscaling {
    enabled = true
  }
  lifecycle {
    prevent_destroy = true
    precondition {
      condition     = !var.generator_enabled || var.generator_network != null
      error_message = "Enabled load pools require the dedicated generator subnet and CIDRs."
    }
    precondition {
      condition     = alltrue([for name in keys(var.pool_bounds) : contains(keys(local.catalog), name)])
      error_message = "Pool overrides must name a declared role."
    }
    precondition {
      condition     = local.pools["linux-default-od"].min == 1 && local.pools["linux-core-od"].min >= 1
      error_message = "The default pool retains a total floor of one and core retains independent stable capacity."
    }
  }
}

resource "google_container_node_pool" "role" {
  for_each = var.enabled ? local.pools : {}
  project  = var.project_id
  name     = each.key
  cluster  = google_container_cluster.outsystems[0].name
  location = var.region
  # One initial zone makes the configured total floor independent of region zone count.
  node_locations     = [var.zones[0]]
  initial_node_count = each.value.min > 0 ? each.value.min : 0
  version            = each.value.os == "windows" ? var.windows_node_version : var.kubernetes_version
  autoscaling {
    total_min_node_count = each.value.min
    total_max_node_count = each.value.max
    location_policy      = "ANY"
  }
  management {
    auto_repair  = true
    auto_upgrade = true
  }
  upgrade_settings {
    max_surge       = 1
    max_unavailable = 0
  }
  network_config {
    # Every role selects its primary subnet, including application pools created after load pools.
    subnetwork = each.value.class == "load" ? var.generator_network.subnetwork : var.subnetwork
    pod_range  = each.value.class == "load" ? var.generator_network.pod_range : var.pod_range
  }
  node_config {
    machine_type    = each.value.machine_type
    image_type      = each.value.os == "windows" ? "WINDOWS_LTSC_CONTAINERD" : "UBUNTU_CONTAINERD"
    spot            = each.value.spot
    service_account = each.value.os == "windows" ? var.node_service_accounts.windows : var.node_service_accounts.linux
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
    disk_type       = "pd-balanced"
    disk_size_gb    = each.value.os == "windows" ? 100 : 50
    labels = {
      "outsystems.astrivant.com/class"    = each.value.class
      "outsystems.astrivant.com/capacity" = each.value.spot ? "spot" : "on-demand"
    }
    tags = [
      "${var.network_tag_prefix}-${each.value.class}",
      "${var.network_tag_prefix}-${each.value.class == "load" ? "generator" : "backend"}",
    ]
    dynamic "taint" {
      for_each = each.value.class == "default" ? [] : [each.value.class]
      content {
        key    = "outsystems.astrivant.com/class"
        value  = taint.value
        effect = "NO_SCHEDULE"
      }
    }
    dynamic "windows_node_config" {
      for_each = each.value.os == "windows" ? [true] : []
      content {
        osversion = "OS_VERSION_LTSC2022"
      }
    }
    dynamic "workload_metadata_config" {
      for_each = each.value.os == "linux" ? [true] : []
      content {
        mode = "GKE_METADATA"
      }
    }
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [initial_node_count]
    precondition {
      condition     = each.value.os != "windows" || !each.value.spot
      error_message = "Windows role pools require on-demand capacity."
    }
  }
}
