output "workload_values" {
  description = "Private workload values delivered after bucket permissions and Workload Identity bindings exist."
  value = var.enabled ? {
    backups = {
      storage = {
        bucket = google_storage_bucket.archives[0].name
        prefix = var.configuration.prefix
      }
      serviceAccount = {
        name     = var.configuration.dumper_service_account
        gcpEmail = google_service_account.dumper[0].email
      }
    }
  } : null
  sensitive = true
  depends_on = [
    google_service_account_iam_member.dumper_workload,
    google_storage_bucket_iam_member.archive_creator,
    google_storage_bucket_iam_member.dumper_reader,
    google_storage_bucket_iam_member.checkpoint_writer,
  ]
}

output "restore_values" {
  description = "Protected read-only restore identity and source references for the manual restore chart."
  value = var.enabled ? {
    serviceAccount = {
      name     = var.configuration.restore_service_account
      gcpEmail = google_service_account.restore[0].email
    }
    storage = {
      bucket = google_storage_bucket.archives[0].name
      prefix = var.configuration.prefix
    }
  } : null
  sensitive  = true
  depends_on = [google_service_account_iam_member.restore_workload, google_storage_bucket_iam_member.restore_reader]
}
