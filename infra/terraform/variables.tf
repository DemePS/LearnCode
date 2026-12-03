variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "eu-west-3"
}

variable "instance_type" {
  description = <<-EOT
    EC2 instance type for the app server. t3.micro (1GiB) cannot build the frontend image: Vite's
    minification pass over Monaco's bundled language data needs on the order of 2GiB by itself, on
    top of whatever the backend's build (uv sync) and the OS/Docker daemon are using at the same
    time. t3.medium (4GiB) gives that headroom without needing swap or build-order tricks.
  EOT
  type    = string
  default = "t3.medium"
}
