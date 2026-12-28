terraform {
  required_version = ">= 1.5.0"
}

variable "service_name" {
  type    = string
  default = "layanan-surat-akademik"
}

variable "app_port" {
  type    = number
  default = 5000
}

output "target_service" {
  value = var.service_name
}