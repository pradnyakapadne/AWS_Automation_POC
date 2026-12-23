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
    error_message = "Only Mumbai is in POC scope."
  }
}
variable "poc_id" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.poc_id))
    error_message = "Choose a valid POC ID."
  }
}
variable "account_alias" {
  type    = string
  default = "standalone-poc"
}
variable "bucket_name" { type = string }
variable "reporter_function_arn" { type = string }
variable "image_uri" {
  description = "Digest-pinned scanner image from the common ECR repository."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}\\.dkr\\.ecr\\.ap-south-1\\.amazonaws\\.com/[a-z0-9/-]+@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "A Mumbai ECR image URI with SHA-256 digest is required."
  }
}
variable "enable_schedule" {
  description = "Daily reporting is configured but disabled. Enable only after approval of scheduled operation and its cost."
  type        = bool
  default     = false
}
variable "enable_owner_tag_write" {
  description = "Owner tagging was verified and disabled after testing. Operational enablement requires approved scope and identity mapping."
  type        = bool
  default     = false
}
variable "owner_write_resource_ids" {
  description = "Exact approved EC2 instance, EBS volume or Elastic IP allocation IDs eligible for owner writes."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for id in var.owner_write_resource_ids : can(regex("^(i|vol|eipalloc)-([0-9a-f]{8}|[0-9a-f]{17})$", id))])
    error_message = "Owner write targets must be exact resource IDs, without wildcards."
  }
}
variable "owner_write_scope" {
  description = "Explicit POC resource IDs or separately approved account-wide EC2, EBS and EIP owner tagging in Mumbai."
  type        = string
  default     = "explicit"
  validation {
    condition     = contains(["explicit", "account"], var.owner_write_scope)
    error_message = "Select explicit or account owner write scope."
  }
}
variable "owner_write_require_absent" {
  description = "Require the owner tag to be absent at IAM authorization time for an absent-tag-only demonstration."
  type        = bool
  default     = false
}
variable "owner_allowlist" {
  type      = list(string)
  sensitive = true
  default   = []
  validation {
    condition     = alltrue([for email in var.owner_allowlist : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", email))])
    error_message = "Owner allowlist entries must be email addresses."
  }
}
variable "identity_map" {
  type      = map(string)
  sensitive = true
  default   = {}
  validation {
    condition     = alltrue([for principal, email in var.identity_map : can(regex("^arn:aws:(iam|sts)::[0-9]{12}:(user|role|assumed-role)/.+$", principal)) && can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", email))])
    error_message = "Use exact principal ARNs and approved email addresses."
  }
}
variable "after_hours_exceptions" {
  type    = map(string)
  default = {}
  validation {
    condition     = alltrue([for id, expiry in var.after_hours_exceptions : can(regex("^i-[0-9a-f]+$", id)) && can(timeadd(expiry, "0s"))])
    error_message = "Use instance IDs and RFC3339 expiry timestamps."
  }
}
