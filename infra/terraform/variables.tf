variable "region" {
  description = "AWS region to deploy into."
  type        = string
  default     = "eu-central-1"
}

variable "environment" {
  description = "Deployment environment name, used in resource names."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be 2-16 lowercase letters, digits or hyphens."
  }
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC (two public and two private /20 subnets are carved from it)."
  type        = string
  default     = "10.40.0.0/16"
}

variable "api_image" {
  description = "Fully qualified API container image, e.g. ghcr.io/<owner>/compliance-center-api:v0.1.0."
  type        = string
}

variable "web_image" {
  description = "Fully qualified web container image."
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate ARN for the HTTPS listener."
  type        = string
}

variable "allowed_ingress_cidrs" {
  description = "CIDR ranges allowed to reach the load balancer. Restrict to your corporate ranges where possible."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.t4g.medium"
}

variable "db_allocated_storage" {
  description = "Initial RDS storage in GiB (autoscaling up to 4x)."
  type        = number
  default     = 50
}

variable "db_password" {
  description = "Master password for PostgreSQL. Supply via TF_VAR_db_password or a secrets manager; never commit it."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.db_password) >= 20
    error_message = "db_password must be at least 20 characters."
  }
}

variable "api_desired_count" {
  description = "Number of API tasks."
  type        = number
  default     = 2
}

variable "web_desired_count" {
  description = "Number of web tasks."
  type        = number
  default     = 2
}

variable "cors_origins" {
  description = "Browser origins allowed to call the API directly (the console itself is same-origin)."
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for application logs."
  type        = number
  default     = 365
}
