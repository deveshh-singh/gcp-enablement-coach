# How we know the service is healthy, and who is told when it isn't.
#
# The promise is a service level objective (SLO): 99% of API requests succeed over
# any 28 days. That leaves an error budget of 1%. Alerts fire on how fast the budget
# is being used (the burn rate), not on single errors, so a short blip doesn't wake
# anyone but a real outage does, within minutes.

resource "google_monitoring_notification_channel" "email" {
  display_name = "Enablement Coach alerts"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
}

locals {
  channels = [google_monitoring_notification_channel.email.id]
}

# Is it up? Checked from several continents every five minutes. /api/ready also
# proves Firestore answers, because without it every quiz is refused.
resource "google_monitoring_uptime_check_config" "api" {
  display_name = "API ready"
  timeout      = "10s"
  period       = "300s"

  http_check {
    path         = "/api/ready"
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = local.api_host
    }
  }
}

resource "google_monitoring_uptime_check_config" "page" {
  display_name = "Page on Cloudflare"
  timeout      = "10s"
  period       = "300s"

  http_check {
    path         = "/"
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }

  content_matchers {
    content = "Enablement Coach"
  }

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = trimprefix(var.public_site, "https://")
    }
  }
}

resource "google_monitoring_alert_policy" "down" {
  for_each = {
    api  = google_monitoring_uptime_check_config.api.uptime_check_id
    page = google_monitoring_uptime_check_config.page.uptime_check_id
  }

  display_name = "Down: ${each.key}"
  combiner     = "OR"

  conditions {
    display_name = "Uptime check failing from 2 or more regions"
    condition_threshold {
      filter          = "metric.type=\"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.label.check_id=\"${each.value}\" AND resource.type=\"uptime_url\""
      comparison      = "COMPARISON_GT"
      threshold_value = 1
      duration        = "600s"
      aggregations {
        alignment_period     = "1200s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.project_id"]
      }
    }
  }

  notification_channels = local.channels
  documentation {
    content   = "The ${each.key} has failed its uptime check for 10 minutes. See RUNBOOK.md, \"The site is down\"."
    mime_type = "text/markdown"
  }
}

# The SLO, measured on what users feel: Cloud Run's own count of requests and their
# response codes. A 5xx is a failure. A 4xx, such as a refused sign-in or a daily
# limit, is the service working as designed.
resource "google_monitoring_custom_service" "api" {
  service_id   = "coach-api"
  display_name = "Enablement Coach API"
}

resource "google_monitoring_slo" "availability" {
  service      = google_monitoring_custom_service.api.service_id
  slo_id       = "availability-99"
  display_name = "99% of API requests succeed, over 28 days"

  goal                = 0.99
  rolling_period_days = 28

  request_based_sli {
    good_total_ratio {
      bad_service_filter   = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\" resource.label.service_name=\"coach-api\" metric.label.response_code_class=\"5xx\""
      total_service_filter = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\" resource.label.service_name=\"coach-api\""
    }
  }
}

# Burn rate 1 spends the budget exactly over 28 days. These two windows are the usual
# pair: a fast burn (14.4x for an hour spends 2% of the budget) pages quickly, and a
# slow burn (6x for six hours spends 5%) catches a steady leak.
resource "google_monitoring_alert_policy" "burn_rate" {
  for_each = {
    fast = { window = "3600s", threshold = 14.4 }
    slow = { window = "21600s", threshold = 6 }
  }

  display_name = "Error budget burning (${each.key})"
  combiner     = "OR"

  conditions {
    display_name = "Burn rate over ${each.value.threshold}x for ${each.value.window}"
    condition_threshold {
      filter          = "select_slo_burn_rate(\"${google_monitoring_slo.availability.name}\", \"${each.value.window}\")"
      comparison      = "COMPARISON_GT"
      threshold_value = each.value.threshold
      duration        = "0s"
    }
  }

  notification_channels = local.channels
  documentation {
    content   = "The API is failing more requests than the SLO allows. See RUNBOOK.md, \"Errors are rising\"."
    mime_type = "text/markdown"
  }
}

# Metrics from the app's own JSON log lines (see app/logs.py). Cloud Run's metrics
# cover every request; these cover quizzes specifically: how long they take, and why
# they fail.
resource "google_logging_metric" "quiz_seconds" {
  name            = "coach/quiz_seconds"
  description     = "Time to answer one quiz request, by material type and status."
  filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"coach-api\" AND jsonPayload.event=\"quiz_request\""
  value_extractor = "EXTRACT(jsonPayload.seconds)"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "s"
    labels {
      key = "kind"
    }
    labels {
      key = "status"
    }
  }
  label_extractors = {
    kind   = "EXTRACT(jsonPayload.kind)"
    status = "EXTRACT(jsonPayload.status)"
  }
  bucket_options {
    explicit_buckets {
      bounds = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180]
    }
  }
}

resource "google_logging_metric" "events" {
  for_each = {
    no_valid_quiz      = "The model's questions failed the checks on every attempt."
    questions_rejected = "One attempt gave too few valid questions."
    not_ready          = "The readiness check couldn't reach Firestore."
  }

  name        = "coach/${each.key}"
  description = each.value
  filter      = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"coach-api\" AND jsonPayload.event=\"${each.key}\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

resource "google_monitoring_alert_policy" "slow_quizzes" {
  display_name = "Quizzes are slow"
  combiner     = "OR"

  conditions {
    display_name = "95th percentile over 90 seconds for 15 minutes"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/${google_logging_metric.quiz_seconds.name}\" AND resource.type=\"cloud_run_revision\""
      comparison      = "COMPARISON_GT"
      threshold_value = 90
      duration        = "900s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_DELTA"
        cross_series_reducer = "REDUCE_PERCENTILE_95"
      }
    }
  }

  notification_channels = local.channels
  documentation {
    content   = "Quizzes take too long, usually because Gemini is busy. See RUNBOOK.md, \"Quizzes are slow\"."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "model_quality" {
  display_name = "Model output failing checks"
  combiner     = "OR"

  conditions {
    display_name = "3 or more quizzes with no valid questions in an hour"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/${google_logging_metric.events["no_valid_quiz"].name}\" AND resource.type=\"cloud_run_revision\""
      comparison      = "COMPARISON_GT"
      threshold_value = 2
      duration        = "0s"
      aggregations {
        alignment_period     = "3600s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }

  notification_channels = local.channels
  documentation {
    content   = "Gemini's questions keep failing validation. A model change is the usual cause. See RUNBOOK.md, \"Quizzes fail the checks\"."
    mime_type = "text/markdown"
  }
}

# Emails on any error logged by the production service, at most once an hour.
# This replaces Error Reporting's notification setting, which can only be set in the console.
resource "google_monitoring_alert_policy" "errors_logged" {
  display_name = "Errors logged in production"
  combiner     = "OR"

  conditions {
    display_name = "A log line at ERROR or above"
    condition_matched_log {
      filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"coach-api\" AND severity>=ERROR"
    }
  }

  alert_strategy {
    notification_rate_limit {
      period = "3600s"
    }
    auto_close = "86400s"
  }

  notification_channels = local.channels
  documentation {
    content   = "The production service logged an error. Open Error Reporting to see it grouped, with the request ID. See RUNBOOK.md, \"Errors are rising\"."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_dashboard" "coach" {
  # Written the way the API returns it (zero positions left out, the default axis spelled out),
  # so that a plan with nothing to do says "No changes".
  dashboard_json = jsonencode({
    displayName = "Enablement Coach"
    mosaicLayout = {
      columns = 12
      tiles = [
        {
          width = 6, height = 4
          widget = {
            title = "Requests by response class"
            xyChart = {
              dataSets = [{
                plotType = "STACKED_BAR", targetAxis = "Y1"
                timeSeriesQuery = { timeSeriesFilter = {
                  filter      = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\" resource.label.service_name=\"coach-api\""
                  aggregation = { alignmentPeriod = "300s", perSeriesAligner = "ALIGN_RATE", crossSeriesReducer = "REDUCE_SUM", groupByFields = ["metric.label.response_code_class"] }
                } }
              }]
            }
          }
        },
        {
          width = 6, height = 4, xPos = 6
          widget = {
            title = "Quiz time, 50th and 95th percentile (s)"
            xyChart = {
              dataSets = [for p in ["REDUCE_PERCENTILE_50", "REDUCE_PERCENTILE_95"] : {
                plotType = "LINE", targetAxis = "Y1"
                timeSeriesQuery = { timeSeriesFilter = {
                  filter      = "metric.type=\"logging.googleapis.com/user/${google_logging_metric.quiz_seconds.name}\" resource.type=\"cloud_run_revision\""
                  aggregation = { alignmentPeriod = "900s", perSeriesAligner = "ALIGN_DELTA", crossSeriesReducer = p }
                } }
              }]
            }
          }
        },
        {
          width = 6, height = 4, yPos = 4
          widget = {
            title = "Model output rejected"
            xyChart = {
              dataSets = [for k in ["questions_rejected", "no_valid_quiz"] : {
                plotType = "STACKED_BAR", targetAxis = "Y1"
                timeSeriesQuery = { timeSeriesFilter = {
                  filter      = "metric.type=\"logging.googleapis.com/user/${google_logging_metric.events[k].name}\" resource.type=\"cloud_run_revision\""
                  aggregation = { alignmentPeriod = "3600s", perSeriesAligner = "ALIGN_SUM", crossSeriesReducer = "REDUCE_SUM" }
                } }
              }]
            }
          }
        },
        {
          width = 6, height = 4, xPos = 6, yPos = 4
          widget = {
            title = "Instances running"
            xyChart = {
              dataSets = [{
                plotType = "LINE", targetAxis = "Y1"
                timeSeriesQuery = { timeSeriesFilter = {
                  filter      = "metric.type=\"run.googleapis.com/container/instance_count\" resource.type=\"cloud_run_revision\" resource.label.service_name=\"coach-api\""
                  aggregation = { alignmentPeriod = "300s", perSeriesAligner = "ALIGN_MAX", crossSeriesReducer = "REDUCE_SUM" }
                } }
              }]
            }
          }
        },
        {
          width = 12, height = 3, yPos = 8
          widget = {
            title = "Error budget left (SLO: 99% over 28 days)"
            scorecard = {
              timeSeriesQuery = { timeSeriesFilter = {
                filter = "select_slo_budget_fraction(\"${google_monitoring_slo.availability.name}\")"
              } }
            }
          }
        },
      ]
    }
  })
}
