variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id)) && var.account_id != "000000000000"
    error_message = "Supply the approved standalone AWS account ID."
  }
}
variable "region" {
  type    = string
  default = "ap-south-1"
  validation {
    condition     = var.region == "ap-south-1"
    error_message = "Only Mumbai is in the approved POC scope."
  }
}
variable "poc_id" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.poc_id))
    error_message = "Choose 3–25 lowercase letters, digits and hyphens starting with a letter."
  }
}
variable "account_alias" {
  type    = string
  default = "standalone-poc"
}
variable "operator_principal_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:(user|role)/.+$", var.operator_principal_arn))
    error_message = "Supply the exact approved standalone IAM user or role ARN."
  }
}
variable "sender_email" {
  type      = string
  sensitive = true
  default   = ""
  validation {
    condition     = var.sender_email == "" || can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.sender_email))
    error_message = "Use an empty sender while SES is deferred, or supply a valid SES sender email."
  }
}
variable "recipient_emails" {
  type      = list(string)
  sensitive = true
  default   = []
  validation {
    condition     = length(var.recipient_emails) <= 50 && length(distinct(var.recipient_emails)) == length(var.recipient_emails) && alltrue([for email in var.recipient_emails : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", email))])
    error_message = "Leave recipients empty while SES is deferred, or supply up to 50 unique approved emails."
  }
}
variable "enable_email_delivery" {
  description = "Enable only after separately approved sender and recipient configuration and verification."
  type        = bool
  default     = false
}
variable "verify_new_identities" {
  description = "Only approved new SES email identities. Existing verified identities can be reused."
  type        = list(string)
  sensitive   = true
  default     = []
  validation {
    condition     = length(distinct(var.verify_new_identities)) == length(var.verify_new_identities) && alltrue([for email in var.verify_new_identities : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", email))])
    error_message = "Provide unique email identities."
  }
}
