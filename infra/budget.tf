# The last line of defence for the bill. The app's own daily limits (app/budget.py)
# stop spending within a day; this emails if the month's spend heads past the budget
# anyway, for example from something the app doesn't count.

resource "google_billing_budget" "monthly" {
  billing_account = var.billing_account
  display_name    = "coach-budget"

  budget_filter {
    projects               = ["projects/${local.project_number}"]
    calendar_period        = "MONTH"
    credit_types_treatment = "INCLUDE_ALL_CREDITS"
  }

  amount {
    specified_amount {
      currency_code = "INR"
      units         = tostring(var.monthly_budget_inr)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }
  # Warns before the money is spent, from Google's forecast for the month.
  threshold_rules {
    threshold_percent = 1.0
    spend_basis       = "FORECASTED_SPEND"
  }

  all_updates_rule {
    monitoring_notification_channels = local.channels
    disable_default_iam_recipients   = false
  }
}
