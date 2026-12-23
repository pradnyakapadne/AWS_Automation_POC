variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id)) && var.account_id != "000000000000"
    error_message = "Supply the approved standalone AWS account ID."
  }
}

variable "create_oidc_provider" {
  description = "Create the GitHub provider only after confirming that it does not already exist."
  type        = bool
  default     = false
}
