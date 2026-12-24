variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id)) && var.account_id != "000000000000"
    error_message = "Supply the approved standalone AWS account."
  }
}
variable "image_uri" {
  description = "Existing digest-pinned scanner image for bootstrap; application releases own subsequent image updates."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}\\.dkr\\.ecr\\.ap-south-1\\.amazonaws\\.com/custodian-poc/scanner@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "Use a digest from the existing Mumbai scanner repository."
  }
}
variable "sender_email" {
  type      = string
  sensitive = true
  validation {
    condition     = can(regex("^[^@\\s{}]+@[^@\\s{}]+\\.[^@\\s{}]+$", var.sender_email))
    error_message = "Use the approved verified SES sender."
  }
}
variable "recipient_emails" {
  type      = list(string)
  sensitive = true
  validation {
    condition     = length(var.recipient_emails) > 0 && length(var.recipient_emails) <= 50 && length(distinct(var.recipient_emails)) == length(var.recipient_emails) && alltrue([for e in var.recipient_emails : can(regex("^[^@\\s{}]+@[^@\\s{}]+\\.[^@\\s{}]+$", e))])
    error_message = "Use one to 50 distinct approved verified recipients."
  }
}
variable "identity_map" {
  type      = map(string)
  sensitive = true
  default   = {}
  validation {
    condition     = alltrue([for principal, email in var.identity_map : can(regex("^arn:aws:iam::[0-9]{12}:user/.+$", principal)) && can(regex("^[^@\\s{}]+@[^@\\s{}]+\\.[^@\\s{}]+$", email))])
    error_message = "Map only explicitly approved IAM users to email addresses."
  }
}
variable "enable_schedule" {
  type    = bool
  default = false
}
variable "enable_owner_tag_write" {
  type    = bool
  default = false
}
