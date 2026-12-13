mock_provider "google" {}

variables {
  enabled              = true
  project_id           = "example-outsystems-project"
  region               = "us-central1"
  zones                = ["us-central1-a", "us-central1-b", "us-central1-c"]
  name                 = "synthetic-outsystems"
  network              = "projects/example-host/global/networks/synthetic-vpc"
  subnetwork           = "projects/example-host/regions/us-central1/subnetworks/synthetic-app"
  pod_range            = "synthetic-app-pods"
  service_range        = "synthetic-services"
  master_ipv4_cidr     = "172.28.0.0/28"
  kubernetes_version   = "1.37.1-gke.3020000"
  windows_node_version = "1.37.1-gke.3020000"
  node_service_accounts = {
    linux   = "synthetic-linux@example-outsystems-project.iam.gserviceaccount.com"
    windows = "synthetic-windows@example-outsystems-project.iam.gserviceaccount.com"
  }
}

run "independent_sql_bounds" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  variables {
    readers_enabled = true
    pool_bounds = {
      linux-sql-read-od  = { min = 1, max = 7 }
      linux-sql-write-od = { min = 1, max = 2 }
    }
  }
  assert {
    condition     = google_container_node_pool.role["linux-sql-read-od"].autoscaling[0].total_max_node_count == 7 && google_container_node_pool.role["linux-sql-write-od"].autoscaling[0].total_max_node_count == 2
    error_message = "Reader and writer ceilings must remain independent."
  }
  assert {
    condition     = google_container_node_pool.role["linux-sql-read-od"].node_config[0].labels["outsystems.astrivant.com/class"] != google_container_node_pool.role["linux-sql-write-od"].node_config[0].labels["outsystems.astrivant.com/class"]
    error_message = "SQL readers and writers must occupy distinct placement classes."
  }
  assert {
    condition     = google_container_node_pool.role["linux-default-od"].autoscaling[0].total_min_node_count == 1 && alltrue([for pool in google_container_node_pool.role : toset(pool.node_locations) == toset(var.zones) && pool.initial_node_count == 0])
    error_message = "Regional pools retain total bounds while the autoscaler can place nodes across every configured zone."
  }
  assert {
    condition = alltrue([for pool in google_container_node_pool.role :
      pool.autoscaling[0].location_policy == (pool.node_config[0].spot ? "ANY" : "BALANCED")
    ])
    error_message = "Stable pools balance zones while Spot pools search all admitted zones."
  }
  assert {
    condition = alltrue([for pool in google_container_node_pool.role :
      pool.node_config[0].image_type == "UBUNTU_CONTAINERD" || (pool.node_config[0].image_type == "WINDOWS_LTSC_CONTAINERD" && !pool.node_config[0].spot)
    ])
    error_message = "Linux requires Ubuntu; Windows requires on-demand LTSC."
  }
}

run "policy_enforcement_is_explicit" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  assert {
    condition = alltrue([for pool in google_container_node_pool.role :
      pool.node_config[0].image_type != "WINDOWS_LTSC_CONTAINERD" || try(pool.node_config[0].windows_node_config[0].osversion == "OS_VERSION_LTSC2022", false)
    ])
    error_message = "Every admitted Windows node must explicitly match the LTSC2022 container kernel contract across supported GKE minors."
  }
  assert {
    condition     = google_container_cluster.outsystems[0].datapath_provider == "ADVANCED_DATAPATH"
    error_message = "The mixed-OS outsystems requires explicit supported network policy enforcement."
  }
}

run "reader_absent_until_enabled" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  assert {
    condition     = !contains(keys(google_container_node_pool.role), "linux-sql-read-od") && !contains(keys(google_container_node_pool.role), "win-sql-write-od")
    error_message = "Inactive readers and the alternate SQL OS must stay absent."
  }
}

run "windows_sql_profile" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  variables {
    sql_os          = "windows"
    readers_enabled = true
  }
  assert {
    condition     = contains(keys(google_container_node_pool.role), "win-sql-read-od") && contains(keys(google_container_node_pool.role), "win-sql-write-od") && !contains(keys(google_container_node_pool.role), "linux-sql-write-od")
    error_message = "The Windows SQL profile keeps separate reader/writer groups and a single backend OS."
  }
}

run "default_floor_is_protected" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  variables {
    pool_bounds = { linux-default-od = { min = 0, max = 2 } }
  }
  expect_failures = [google_container_cluster.outsystems]
}

run "role_tags_bind_the_foundation_gateway" {
  command = plan
  module {
    source = "../../terraform/modules/cluster"
  }
  variables {
    network_tag_prefix = "synthetic"
  }
  assert {
    condition = (
      toset(google_container_node_pool.role["win-iis-read-od"].node_config[0].tags) == toset(["synthetic-iis-read", "synthetic-backend"])
      && toset(google_container_node_pool.role["win-iis-write-od"].node_config[0].tags) == toset(["synthetic-iis-write", "synthetic-backend"])
      && !contains(google_container_node_pool.role["linux-sql-write-od"].node_config[0].tags, "synthetic-iis-read")
    )
    error_message = "The Gateway targets only IIS role nodes while cluster transport uses the shared backend tag."
  }
}
