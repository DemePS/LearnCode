variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "eu-west-3"
}

variable "instance_type" {
  description = "EC2 instance type for the app server"
  type        = string
  default     = "t3.micro"
}

variable "github_client_id" {
  description = "GitHub OAuth App client id (not secret)"
  type        = string
}

variable "github_client_secret" {
  description = "GitHub OAuth App client secret"
  type        = string
  sensitive   = true
}

variable "learncode_secret_key" {
  description = "Fernet key that encrypts stored GitHub tokens (LEARNCODE_SECRET_KEY)"
  type        = string
  sensitive   = true
}

variable "deepseek_api_key" {
  description = "DeepSeek API key used by the agent"
  type        = string
  sensitive   = true
}
