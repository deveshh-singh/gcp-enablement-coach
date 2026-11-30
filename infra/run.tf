# The API, twice: production, and staging, which gets each release first.
#
# Both run the same image. They differ only in their settings: staging keeps its
# Firestore documents under a "staging-" prefix and has a smaller daily budget.
#
# Terraform owns how the services are configured. The Deploy workflow owns which
# image runs and where traffic goes, so Terraform ignores those fields.

locals {
  environments = {
    production = {
      name           = "coach-api"
      public_site    = var.public_site
      api_url        = "https://${local.api_host}"
      prefix         = ""
      daily_calls    = 200
      max_instances  = var.max_instances
      initial_image  = null # already running; never replaced by Terraform
      allow_deletion = false
    }
    staging = {
      name           = "coach-api-staging"
      public_site    = "https://${local.staging_host}"
      api_url        = "https://${local.staging_host}"
      prefix         = "staging-"
      daily_calls    = 50
      max_instances  = 1
      initial_image  = "us-docker.pkg.dev/cloudrun/container/hello"
      allow_deletion = true
    }
  }
}

resource "google_cloud_run_v2_service" "api" {
  for_each = local.environments

  name                = each.value.name
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = !each.value.allow_deletion

  template {
    service_account                  = google_service_account.runtime.email
    timeout                          = "300s" # a job posting with web research can take two minutes
    max_instance_request_concurrency = 80

    scaling {
      min_instance_count = 0 # scale to nothing when idle: the cost of a cold start is a few seconds
      max_instance_count = each.value.max_instances
    }

    containers {
      image = coalesce(each.value.initial_image, "${var.region}-docker.pkg.dev/${var.project_id}/coach/coach-api:latest")

      resources {
        limits = {
          cpu    = "1000m"
          memory = "512Mi"
        }
        startup_cpu_boost = true
        cpu_idle          = true # billed only while handling requests
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "APP_ENV"
        value = each.key
      }
      env {
        name  = "PUBLIC_SITE"
        value = each.value.public_site
      }
      env {
        name  = "API_URL"
        value = each.value.api_url
      }
      env {
        name  = "FIRESTORE_PREFIX"
        value = each.value.prefix
      }
      env {
        name  = "DAILY_MODEL_CALLS"
        value = tostring(each.value.daily_calls)
      }

      # Cloud Run sends traffic only once this answers, and restarts a copy that stops.
      startup_probe {
        http_get {
          path = "/api/health"
        }
        period_seconds    = 2
        failure_threshold = 30
      }
      liveness_probe {
        http_get {
          path = "/api/health"
        }
        period_seconds = 30
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image, # set by the Deploy workflow
      template[0].revision,            # each deploy names its revision
      traffic,                         # moved by the Deploy workflow
      client,
      client_version,
      template[0].labels,
      template[0].annotations,
      build_config, # left behind by an earlier `gcloud run deploy --source`
    ]
  }

  depends_on = [google_project_service.apis]
}

# Anyone may call the API: sign-in is checked by the app itself, per route.
resource "google_cloud_run_v2_service_iam_member" "public" {
  for_each = google_cloud_run_v2_service.api
  name     = each.value.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}
