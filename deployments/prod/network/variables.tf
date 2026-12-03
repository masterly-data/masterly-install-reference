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
  type        = string
  description = "The VNet's address space, a /21 or larger. The private-endpoint subnet, the runner subnet and the front, app and workers environment subnets, a /24 each, are carved from it at fixed positions (main.tf gives the layout)."
  default     = "10.20.0.0/21"

  validation {
    condition     = can(cidrnetmask(var.address_space)) && tonumber(split("/", var.address_space)[1]) <= 21
    error_message = "address_space must be a valid CIDR of /21 or larger."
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
}

variable "tags" {
  type        = map(string)
  description = "Tags on every resource. Include any your Azure Policy requires on resource groups."
  default     = {}
}
