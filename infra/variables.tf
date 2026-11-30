variable "project_id" {
  description = "The Google Cloud project."
  type        = string
  default     = "enablement-coach-ds26"
}

variable "region" {
  description = "Where the API, Firestore and images live. Mumbai, near the users."
  type        = string
  default     = "asia-south1"
}

variable "github_repository" {
  description = "The only repository allowed to deploy, as owner/name."
  type        = string
  default     = "deveshh-singh/gcp-enablement-coach"
}

variable "github_owner_id" {
  description = "The repository owner's numeric GitHub ID. Unlike a name, it can't be re-registered by someone else."
  type        = string
  default     = "36027486"
}

variable "public_site" {
  description = "The page on Cloudflare, the only site allowed to call the API from a browser."
  type        = string
  default     = "https://coach.devesh-singh.com"
}

variable "alert_email" {
  description = "Where alerts go. Kept out of the repository: set it in terraform.tfvars, which git ignores."
  type        = string
  sensitive   = true
}

variable "billing_account" {
  description = "The billing account the budget watches."
  type        = string
  default     = "018009-FC5F92-87E5F2"
}

variable "monthly_budget_inr" {
  description = "Monthly spend, in rupees, that triggers budget emails at 50%, 90% and 100%."
  type        = number
  default     = 880
}

variable "max_instances" {
  description = "Most copies of the API at once. Firestore holds all shared state, so more than one is safe."
  type        = number
  default     = 3
}
