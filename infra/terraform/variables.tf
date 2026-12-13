variable "aws_region" {
  description = "AWS region to build in. eu-west-1 works without any opt-in."
  type        = string
  default     = "eu-west-1"
}

variable "instance_type" {
  description = "Size of the one server. t3.micro is free-tier eligible but tight on memory."
  type        = string
  default     = "t3.small"
}

variable "allowed_cidr" {
  description = "Who may open the website. 0.0.0.0/0 means everyone."
  type        = string
  default     = "0.0.0.0/0"
}

variable "alert_email" {
  description = "Email for the monthly cost alert. Leave empty to skip the alert."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "The cost alert fires when the forecast passes this many US dollars."
  type        = number
  default     = 20
}
