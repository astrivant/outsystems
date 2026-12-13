mock_provider "google" {}

variables {
  project_id = "synthetic-project"
  location   = "europe-west1"
}

run "disabled_has_no_archive_infrastructure" {
  command = plan
  module {
    source = "../../terraform/modules/backups"
  }
  assert {
    condition     = length(google_storage_bucket.archives) == 0 && output.workload_values == null
    error_message = "Disabled backup infrastructure must remain empty."
  }
}

run "dedicated_bucket_and_keyless_roles" {
  command = plan
  module {
    source = "../../terraform/modules/backups"
  }
  variables {
    enabled = true
  }
  assert {
    condition = (
      google_storage_bucket.archives[0].name == "synthetic-project-sql-archives"
      && google_storage_bucket.archives[0].public_access_prevention == "enforced"
      && google_storage_bucket.archives[0].uniform_bucket_level_access
      && google_storage_bucket.archives[0].versioning[0].enabled
      && !google_storage_bucket.archives[0].force_destroy
      && length(google_storage_bucket.archives[0].lifecycle_rule) == 0
    )
    error_message = "Archives require a separate private, versioned bucket with retained recovery chains."
  }
  assert {
    condition = (
      google_storage_bucket_iam_member.restore_reader[0].role == "roles/storage.objectViewer"
      && google_storage_bucket_iam_member.archive_creator[0].role == "roles/storage.objectCreator"
      && endswith(google_service_account_iam_member.dumper_workload[0].member, "[sql-data/sql-backup]")
      && endswith(google_service_account_iam_member.restore_workload[0].member, "[sql-data/sql-restore]")
      && endswith(google_storage_bucket_iam_member.checkpoint_writer[0].condition[0].expression, "/database/state.json'")
    )
    error_message = "Publisher and restore identities must preserve separate keyless and object-level permissions."
  }
}

run "custom_namespace_and_chain_prefix" {
  command = plan
  module {
    source = "../../terraform/modules/backups"
  }
  variables {
    enabled       = true
    namespace     = "recovery-data"
    configuration = { prefix = "database/new-fork", dumper_service_account = "archive-writer" }
  }
  assert {
    condition = (
      endswith(google_service_account_iam_member.dumper_workload[0].member, "[recovery-data/archive-writer]")
      && endswith(google_storage_bucket_iam_member.checkpoint_writer[0].condition[0].expression, "/database/new-fork/state.json'")
    )
    error_message = "Namespace and chain overrides must flow through Workload Identity and checkpoint permissions."
  }
}

run "cross_prefix_traversal_rejected" {
  command = plan
  module {
    source = "../../terraform/modules/backups"
  }
  variables {
    configuration = { prefix = "database/../escape" }
  }
  expect_failures = [var.configuration]
}
