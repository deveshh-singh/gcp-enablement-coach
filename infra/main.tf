# Everything Enablement Coach runs on, in one place, so it can be reviewed, rebuilt
# and changed through pull requests rather than by clicking in the console.
#
# The project, Firestore database, production service, service accounts and budget
# existed before this file did. imports.tf adopts them without recreating them.
#
#   cd infra
#   terraform init
#   terraform plan     # read the plan before anything else
#   terraform apply

terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }

  # State lives in a versioned bucket, not on a laptop, so it can't be lost and two
  # people can't apply at once. Create the bucket first (see LEARNING-CHECKLIST.md).
  backend "gcs" {
    bucket = "enablement-coach-ds26-tfstate"
    prefix = "coach"
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

data "google_project" "this" {}

locals {
  project_number = data.google_project.this.number
  api_host       = "coach-api-${local.project_number}.${var.region}.run.app"
  staging_host   = "coach-api-staging-${local.project_number}.${var.region}.run.app"
}

# The APIs the system uses. Turning one off in the console would break the app, so
# they're declared here and Terraform turns them back on.
resource "google_project_service" "apis" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudbuild.googleapis.com",
    "firestore.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "identitytoolkit.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "sts.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}
