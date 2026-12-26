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
    condition     = can(regex("^[0-9]{12}\\.dkr\\.ecr\\.[a-z0-9-]+\\.amazonaws\\.com/custodian-poc/scanner@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "Use a digest from the existing regional scanner repository."
  }
}
