# These existed before Terraform managed them. An import block adopts an existing
# resource into state on the next apply, without recreating or changing it unless
# the configuration differs; `terraform plan` shows any such difference first.

import {
  to = google_service_account.runtime
  id = "projects/enablement-coach-ds26/serviceAccounts/coach-sa@enablement-coach-ds26.iam.gserviceaccount.com"
}

import {
  to = google_service_account.build
  id = "projects/enablement-coach-ds26/serviceAccounts/coach-build@enablement-coach-ds26.iam.gserviceaccount.com"
}

import {
  to = google_firestore_database.main
  id = "projects/enablement-coach-ds26/databases/(default)"
}

import {
  to = google_cloud_run_v2_service.api["production"]
  id = "projects/enablement-coach-ds26/locations/asia-south1/services/coach-api"
}

import {
  to = google_billing_budget.monthly
  id = "billingAccounts/018009-FC5F92-87E5F2/budgets/8fbb9f72-484e-4377-a2d6-cc8cceeb2e0a"
}
