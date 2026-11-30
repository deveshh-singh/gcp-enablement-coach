# Three identities, each with only what it needs.
#
#   coach-sa       the API itself, at runtime
#   coach-deployer GitHub Actions, to push images and roll out revisions
#   coach-build    Cloud Build, only for a manual `gcloud run deploy --source`
#
# No identity has a key. The API gets short-lived credentials from Cloud Run's
# metadata server, and GitHub gets them through Workload Identity Federation.

resource "google_service_account" "runtime" {
  account_id   = "coach-sa"
  display_name = "coach-sa"
  description  = "Runs the Enablement Coach API on Cloud Run"
}

resource "google_project_iam_member" "runtime" {
  for_each = toset([
    "roles/aiplatform.user", # call Gemini on Vertex AI
    "roles/datastore.user",  # read and write Firestore documents
    "roles/logging.logWriter",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_service_account" "deployer" {
  account_id   = "coach-deployer"
  display_name = "GitHub Actions deployer"
  description  = "Used only by the Deploy workflow on main, through Workload Identity Federation."
}

# Roll out new revisions and move traffic, but not change IAM or delete services.
resource "google_project_iam_member" "deployer_run" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = "serviceAccount:${google_service_account.deployer.email}"
}

# A revision runs as coach-sa, so deploying one means acting as coach-sa. This grant
# is on that one account, not on every account in the project.
resource "google_service_account_iam_member" "deployer_acts_as_runtime" {
  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_artifact_registry_repository_iam_member" "deployer_push" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_service_account" "build" {
  account_id   = "coach-build"
  display_name = "Coach build"
}

resource "google_project_iam_member" "build" {
  project = var.project_id
  role    = "roles/run.builder"
  member  = "serviceAccount:${google_service_account.build.email}"
}
