variable "subscription_id" {
  type        = string
  description = "The Azure subscription this Install lands in."
}

variable "install" {
  type        = string
  description = "A short name for this Install, the same in network/ and install/, e.g. \"prod\". Used in resource names."
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,11}$", var.install))
    error_message = "install must be 2-12 lowercase letters and digits, starting with a letter."
  }
}

variable "location" {
  type        = string
  description = "Azure region for the network. Must be the install's region."
  default     = "swedencentral"
}

variable "address_space" {
  type        = list(string)
  description = "The VNet's address space: one or more CIDRs. When the first is a /21 or larger, every subnet prefix left unset takes its fixed /24 in it (main.tf gives the layout). When the first is smaller, as with a /24 and a /28, set every subnet prefix: private_endpoints_, front_, app_ and workers_subnet_prefix, and runner_subnet_prefix unless create_runner_subnet is false."
  default     = ["10.20.0.0/21"]

  validation {
    condition     = length(var.address_space) > 0 && alltrue([for c in var.address_space : can(cidrnetmask(c))])
    error_message = "address_space must list at least one CIDR, such as [\"10.20.0.0/21\"] or [\"10.40.0.0/24\", \"10.40.1.0/28\"]."
  }
}

variable "private_endpoints_subnet_prefix" {
  type        = string
  description = "The private-endpoint subnet, snet-pe, inside address_space. Null takes its fixed /24 when the first address_space CIDR is a /21 or larger. A /28 is enough for the private endpoints this template's install creates."
  default     = null

  validation {
    condition     = var.private_endpoints_subnet_prefix == null || can(cidrnetmask(var.private_endpoints_subnet_prefix))
    error_message = "private_endpoints_subnet_prefix must be null or a CIDR."
  }
}

variable "front_subnet_prefix" {
  type        = string
  description = "The front environment's subnet, snet-front, inside address_space: a /27 or larger. Null takes its fixed /24 when the first address_space CIDR is a /21 or larger."
  default     = null

  validation {
    condition     = var.front_subnet_prefix == null || can(cidrnetmask(var.front_subnet_prefix))
    error_message = "front_subnet_prefix must be null or a CIDR."
  }
}

variable "app_subnet_prefix" {
  type        = string
  description = "The app environment's subnet, snet-app, inside address_space: a /27 or larger. Null takes its fixed /24 when the first address_space CIDR is a /21 or larger."
  default     = null

  validation {
    condition     = var.app_subnet_prefix == null || can(cidrnetmask(var.app_subnet_prefix))
    error_message = "app_subnet_prefix must be null or a CIDR."
  }
}

variable "workers_subnet_prefix" {
  type        = string
  description = "The workers environment's subnet, snet-workers, inside address_space: a /27 or larger. Null takes its fixed /24 when the first address_space CIDR is a /21 or larger."
  default     = null

  validation {
    condition     = var.workers_subnet_prefix == null || can(cidrnetmask(var.workers_subnet_prefix))
    error_message = "workers_subnet_prefix must be null or a CIDR."
  }
}

variable "create_runner_subnet" {
  type        = bool
  description = "Whether to create snet-runner, where the runner that plans and applies install/ runs. Set false when that runner is outside this network, for example in a peered one (then set MASTERLY_RUNNER_NETWORKS)."
  default     = true
}

variable "runner_subnet_prefix" {
  type        = string
  description = "The runner subnet, snet-runner, inside address_space. Null takes its fixed /24 when the first address_space CIDR is a /21 or larger. A Container Apps job agent needs a /27 or larger."
  default     = null

  validation {
    condition     = var.runner_subnet_prefix == null || can(cidrnetmask(var.runner_subnet_prefix))
    error_message = "runner_subnet_prefix must be null or a CIDR."
  }
}

variable "github_business_id" {
  type        = string
  description = "For GitHub-hosted runners with Azure private networking (GitHub Team or Enterprise Cloud): your GitHub organization's or enterprise's databaseId. Set it and this root creates the GitHub.Network/networkSettings resource on the runner subnet; its id is the `network_settings_id` output, which you paste into a hosted compute network configuration in GitHub. Leave null for a self-hosted runner."
  default     = null
}

variable "runner_subnet_delegation" {
  type        = string
  description = "For an Azure DevOps agent in the runner subnet (docs/azure-devops.md, step 4): \"Microsoft.DevOpsInfrastructure/pools\" for Managed DevOps Pools, or \"Microsoft.App/environments\" for a Container Apps job agent. Leave null for a VM agent, or when github_business_id is set: a subnet takes one delegation."
  default     = null

  validation {
    condition     = var.runner_subnet_delegation == null || contains(["Microsoft.DevOpsInfrastructure/pools", "Microsoft.App/environments"], coalesce(var.runner_subnet_delegation, "none"))
    error_message = "runner_subnet_delegation must be null, \"Microsoft.DevOpsInfrastructure/pools\" or \"Microsoft.App/environments\"."
  }

  validation {
    condition     = var.runner_subnet_delegation == null || var.github_business_id == null
    error_message = "Set runner_subnet_delegation or github_business_id, not both: the runner subnet takes one delegation."
  }

  validation {
    condition     = var.create_runner_subnet || (var.runner_subnet_delegation == null && var.github_business_id == null)
    error_message = "runner_subnet_delegation and github_business_id configure snet-runner, so they need create_runner_subnet = true."
  }
}

variable "tags" {
  type        = map(string)
  description = "Tags on every resource. Include any your Azure Policy requires on resource groups."
  default     = {}
}
