# Copy these into the repository's Actions variables (Settings > Secrets and
# variables > Actions > Variables). None of them is secret.

output "GCP_PROJECT" {
  value = var.project_id
}

output "GCP_WORKLOAD_IDENTITY_PROVIDER" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "GCP_DEPLOY_SERVICE_ACCOUNT" {
  value = google_service_account.deployer.email
}

output "API_URL" {
  value = "https://${local.api_host}"
}

output "STAGING_URL" {
  value = "https://${local.staging_host}"
}

output "DASHBOARD" {
  value = "https://console.cloud.google.com/monitoring/dashboards/builder/${element(split("/", google_monitoring_dashboard.coach.id), 3)}?project=${var.project_id}"
}
