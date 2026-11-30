# Firestore, and the registry the pipeline pushes images to.

resource "google_firestore_database" "main" {
  name                    = "(default)"
  location_id             = var.region
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_ENABLED"

  lifecycle {
    prevent_destroy = true
  }
}

# Firestore deletes a document once the time in its `expires_at` field has passed,
# usually within a day. Quizzes last an hour, visitor counts two hours and usage
# records 90 days. The app also checks the time itself, so a late deletion is harmless.
#
# Leaving index_config empty switches off indexing for the field. Nothing queries it,
# and indexing an ever-increasing timestamp would concentrate writes in one place.
locals {
  ttl_collections = toset(flatten([
    for prefix in ["", "staging-"] : ["${prefix}quizzes", "${prefix}visitors", "${prefix}usage"]
  ]))
}

resource "google_firestore_field" "expires_at" {
  for_each   = setunion(local.ttl_collections, ["users"]) # "users" sits under each day's usage document
  database   = google_firestore_database.main.name
  collection = each.value
  field      = "expires_at"

  ttl_config {}
  index_config {}
}

resource "google_artifact_registry_repository" "images" {
  repository_id = "coach"
  location      = var.region
  format        = "DOCKER"
  description   = "API images, tagged with the commit they were built from."

  # Keep the last 10 releases for rollback; delete the rest after 30 days.
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "2592000s"
    }
  }

  depends_on = [google_project_service.apis]
}
