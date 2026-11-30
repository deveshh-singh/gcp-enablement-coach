# Lets GitHub Actions deploy without a stored Google key.
#
# For each run, GitHub signs a short-lived OIDC token that says which repository,
# branch and workflow it came from. Google checks the signature and the condition
# below, then swaps it for credentials that last an hour. A fork, another repository
# or another branch gets nothing.

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-actions"
  display_name                       = "GitHub Actions OIDC"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"             = "assertion.sub"
    "attribute.repository"       = "assertion.repository"
    "attribute.repository_owner" = "assertion.repository_owner_id"
    "attribute.ref"              = "assertion.ref"
  }

  # Only this repository's main branch, and only while its owner keeps the same ID.
  attribute_condition = <<-EOT
    assertion.repository == "${var.github_repository}" &&
    assertion.repository_owner_id == "${var.github_owner_id}" &&
    assertion.ref == "refs/heads/main"
  EOT
}

resource "google_service_account_iam_member" "github_deploys" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}
