locals {
  bucket_name   = coalesce(var.configuration.bucket_name, "${var.project_id}-sql-archives")
  root          = "projects/_/buckets/${local.bucket_name}/objects/${var.configuration.prefix}/"
  dumper_email  = var.configuration.existing_identities == null ? try(google_service_account.dumper[0].email, "") : var.configuration.existing_identities.dumper
  restore_email = var.configuration.existing_identities == null ? try(google_service_account.restore[0].email, "") : var.configuration.existing_identities.restore
}

# This new data bucket has its own lifecycle and ownership, independent of the Terraform backend.
resource "google_storage_bucket" "archives" {
  count                       = var.enabled ? 1 : 0
  project                     = var.project_id
  name                        = local.bucket_name
  location                    = var.location
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  versioning {
    enabled = true
  }
  lifecycle {
    prevent_destroy = true
  }
}

resource "google_service_account" "dumper" {
  count        = var.enabled && var.configuration.existing_identities == null ? 1 : 0
  project      = var.project_id
  account_id   = "${var.configuration.identity_prefix}-backup"
  display_name = "Database archive publisher"
}

resource "google_service_account" "restore" {
  count        = var.enabled && var.configuration.existing_identities == null ? 1 : 0
  project      = var.project_id
  account_id   = "${var.configuration.identity_prefix}-restore"
  display_name = "Database archive reader"
}

resource "google_service_account_iam_member" "dumper_workload" {
  count              = var.enabled ? 1 : 0
  service_account_id = "projects/${var.project_id}/serviceAccounts/${local.dumper_email}"
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[${var.namespace}/${var.configuration.dumper_service_account}]"
}

resource "google_service_account_iam_member" "restore_workload" {
  count              = var.enabled ? 1 : 0
  service_account_id = "projects/${var.project_id}/serviceAccounts/${local.restore_email}"
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[${var.namespace}/${var.configuration.restore_service_account}]"
}

# Published archives and manifests are create-once. The writer can mutate only the isolated checkpoint.
resource "google_storage_bucket_iam_member" "archive_creator" {
  count  = var.enabled ? 1 : 0
  bucket = google_storage_bucket.archives[0].name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${local.dumper_email}"
  condition {
    title      = "recovery_archive_creation"
    expression = "resource.name.startsWith('${local.root}archives/') || resource.name.startsWith('${local.root}manifests/')"
  }
}

resource "google_storage_bucket_iam_member" "dumper_reader" {
  count  = var.enabled ? 1 : 0
  bucket = google_storage_bucket.archives[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${local.dumper_email}"
  condition {
    title      = "recovery_chain_read"
    expression = "resource.name.startsWith('${local.root}')"
  }
}

resource "google_storage_bucket_iam_member" "checkpoint_writer" {
  count  = var.enabled ? 1 : 0
  bucket = google_storage_bucket.archives[0].name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${local.dumper_email}"
  condition {
    title      = "single_recovery_checkpoint"
    expression = "resource.name == '${local.root}state.json'"
  }
}

resource "google_storage_bucket_iam_member" "restore_reader" {
  count  = var.enabled ? 1 : 0
  bucket = google_storage_bucket.archives[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${local.restore_email}"
  condition {
    title      = "recovery_chain_read"
    expression = "resource.name.startsWith('${local.root}')"
  }
}
