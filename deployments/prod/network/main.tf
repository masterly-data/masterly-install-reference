# The network this Install runs in, applied BEFORE install/.
#
# It exists as its own root because the install's Key Vault is private-endpoint-only in
# production: whatever applies install/ has to reach the vault from inside this network, so
# the network (and the runner subnet in it) must already exist. Nothing here touches a vault,
# so this root applies from anywhere, a GitHub-hosted runner included.
#
# Your platform team already owns a spoke? Delete this directory, and give install/ your own
# subnet ids: a private-endpoint subnet, the front, app and workers environment subnets (each /27
# or larger, delegated to Microsoft.App/environments, carrying the rules below), and somewhere
# your runner can reach them all.
#
# Where the subnets go. With a /21 or larger as the first address_space CIDR, any subnet prefix
# left unset takes its fixed /24 in it: .0 and .1 free, .2 snet-pe, .3 snet-runner, .4 free,
# .5 snet-front, .6 snet-app, .7 snet-workers. The last three are where the module would put them
# on a network it builds itself (its docs/networking.md, "The environment subnets"). With a smaller
# allocation, such as a /24 and a /28, every prefix is set in terraform.tfvars, which has the
# module's worked layout for that case (docs/networking.md, "A /24 and a /28"). The install runs
# no runtime environment (install/main.tf, retire_runtime_environment), so it needs no runtime
# subnet.

locals {
  first_cidr = var.address_space[0]
  first_bits = tonumber(split("/", local.first_cidr)[1])

  # The fixed /24 positions, used for any prefix left unset when the first CIDR is a /21 or larger.
  fixed = local.first_bits <= 21 ? {
    for name, index in { private_endpoints = 2, runner = 3, front = 5, app = 6, workers = 7 } :
    name => cidrsubnet(local.first_cidr, 24 - local.first_bits, index)
  } : {}

  prefixes = {
    private_endpoints = var.private_endpoints_subnet_prefix != null ? var.private_endpoints_subnet_prefix : lookup(local.fixed, "private_endpoints", null)
    runner            = !var.create_runner_subnet ? null : var.runner_subnet_prefix != null ? var.runner_subnet_prefix : lookup(local.fixed, "runner", null)
    front             = var.front_subnet_prefix != null ? var.front_subnet_prefix : lookup(local.fixed, "front", null)
    app               = var.app_subnet_prefix != null ? var.app_subnet_prefix : lookup(local.fixed, "app", null)
    workers           = var.workers_subnet_prefix != null ? var.workers_subnet_prefix : lookup(local.fixed, "workers", null)
  }

  # The subnets this plan creates, and any of them with no prefix to take.
  wanted  = [for name in keys(local.prefixes) : name if name != "runner" || var.create_runner_subnet]
  missing = [for name in local.wanted : name if local.prefixes[name] == null]

  present = { for name in local.wanted : name => local.prefixes[name] if local.prefixes[name] != null }

  # Each prefix inside one of the address_space CIDRs.
  outside = [
    for name, prefix in local.present : name
    if !anytrue([
      for a in var.address_space :
      tonumber(split("/", prefix)[1]) >= tonumber(split("/", a)[1]) &&
      cidrhost("${cidrhost(prefix, 0)}/${split("/", a)[1]}", 0) == cidrhost(a, 0)
    ])
  ]

  # A workload profiles environment needs a /27 or larger.
  too_small = [
    for name, prefix in local.present : name
    if contains(["front", "app", "workers"], name) && tonumber(split("/", prefix)[1]) > 27
  ]

  # The front, app and workers Container Apps environments (module 0.25.0 and later, ADR 0120).
  environment_prefixes = { for name in ["front", "app", "workers"] : name => local.prefixes[name] }
}

resource "azurerm_resource_group" "network" {
  name     = "rg-masterly-${var.install}-network"
  location = var.location
  tags     = var.tags
}

resource "azurerm_virtual_network" "install" {
  name                = "vnet-masterly-${var.install}"
  location            = azurerm_resource_group.network.location
  resource_group_name = azurerm_resource_group.network.name
  address_space       = var.address_space
  tags                = var.tags

  lifecycle {
    precondition {
      condition     = length(local.missing) == 0
      error_message = "No prefix for ${join(", ", local.missing)}: address_space starts with a CIDR smaller than /21, so set each subnet's prefix in terraform.tfvars (or create_runner_subnet = false for no runner subnet)."
    }
    precondition {
      condition     = length(local.outside) == 0
      error_message = "The ${join(", ", local.outside)} subnet prefix is not inside address_space."
    }
    precondition {
      condition     = length(local.too_small) == 0
      error_message = "The ${join(", ", local.too_small)} subnet must be a /27 or larger: a Container Apps workload profiles environment needs one."
    }
  }
}

resource "azurerm_subnet" "private_endpoints" {
  name                 = "snet-pe"
  resource_group_name  = azurerm_resource_group.network.name
  virtual_network_name = azurerm_virtual_network.install.name
  address_prefixes     = [local.prefixes.private_endpoints]
}

resource "azurerm_subnet" "runner" {
  count = var.create_runner_subnet ? 1 : 0

  name                 = "snet-runner"
  resource_group_name  = azurerm_resource_group.network.name
  virtual_network_name = azurerm_virtual_network.install.name
  address_prefixes     = [local.prefixes.runner]

  # GitHub-hosted runners with Azure private networking need the subnet delegated to
  # GitHub.Network/networkSettings. A self-hosted runner on a VM needs no delegation.
  dynamic "delegation" {
    for_each = var.github_business_id == null ? [] : [1]
    content {
      name = "github"
      service_delegation {
        name    = "GitHub.Network/networkSettings"
        actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
      }
    }
  }

  # Azure DevOps agents: Managed DevOps Pools need the subnet delegated to
  # Microsoft.DevOpsInfrastructure/pools, and a Container Apps job agent to
  # Microsoft.App/environments. Declared here so that the next apply of this root does not
  # remove a delegation made by hand.
  dynamic "delegation" {
    for_each = var.runner_subnet_delegation == null ? [] : [var.runner_subnet_delegation]
    content {
      name = "agents"
      service_delegation {
        name    = delegation.value
        actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
      }
    }
  }
}

# The runner subnet became optional; an Install created before keeps its subnet in place.
moved {
  from = azurerm_subnet.runner
  to   = azurerm_subnet.runner[0]
}

# Requires the GitHub.Network resource provider to be registered on the subscription
# (README.md, "Before the first apply").
resource "azapi_resource" "github_network_settings" {
  count     = var.github_business_id == null ? 0 : 1
  type      = "GitHub.Network/networkSettings@2024-04-02"
  name      = "ns-masterly-${var.install}-runner"
  location  = azurerm_resource_group.network.location
  parent_id = azurerm_resource_group.network.id
  tags      = var.tags

  body = {
    properties = {
      subnetId   = azurerm_subnet.runner[0].id
      businessId = var.github_business_id
    }
  }

  response_export_values = ["tags.GitHubId"]
}

# --- The environment subnets ---------------------------------------------------------------
#
# The module attaches no NSG to a subnet it is given, so the rules it would write on a network it
# builds are here instead: its docs/networking.md, "The environment subnets", has the tables and
# why. Two rows on each are not optional: without the AzureLoadBalancer rule and the rule for
# traffic within the subnet, a Container Apps environment provisions and then serves nothing.
#
# The front environment is public, and its only inbound filter is the apps' ingress_allowed_cidrs
# (install/terraform.tfvars): an NSG rule cannot express that list. The app environment admits
# HTTPS from the front subnet only, and the workers environment admits no caller. Neither admits
# VirtualNetwork, which would let in every peered network.

resource "azurerm_subnet" "environment" {
  for_each = local.environment_prefixes

  name                 = "snet-${each.key}"
  resource_group_name  = azurerm_resource_group.network.name
  virtual_network_name = azurerm_virtual_network.install.name
  address_prefixes     = [each.value]

  delegation {
    name = "aca"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

locals {
  # Inbound rules each environment subnet carries ahead of the platform rows and the deny.
  environment_ingress = {
    front = [{
      name   = "allow-app-ingress"
      source = "Internet"
      ports  = ["80", "443", "31080", "31443"]
    }]
    app = [{
      name   = "allow-https-from-front-subnet"
      source = local.environment_prefixes.front
      ports  = ["443", "31443"]
    }]
    workers = []
  }
}

resource "azurerm_network_security_group" "environment" {
  for_each = local.environment_prefixes

  name                = "nsg-masterly-${var.install}-${each.key}"
  location            = azurerm_resource_group.network.location
  resource_group_name = azurerm_resource_group.network.name
  tags                = var.tags

  dynamic "security_rule" {
    for_each = local.environment_ingress[each.key]
    content {
      name                       = security_rule.value.name
      priority                   = 100
      direction                  = "Inbound"
      access                     = "Allow"
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_ranges    = security_rule.value.ports
      source_address_prefix      = security_rule.value.source
      destination_address_prefix = each.value
    }
  }

  security_rule {
    name                       = "allow-azure-load-balancer"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "30000-32767"
    source_address_prefix      = "AzureLoadBalancer"
    destination_address_prefix = each.value
  }

  security_rule {
    name                       = "allow-within-subnet"
    priority                   = 120
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = each.value
    destination_address_prefix = each.value
  }

  security_rule {
    name                       = "deny-all-inbound"
    priority                   = 4000
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "environment" {
  for_each = local.environment_prefixes

  subnet_id                 = azurerm_subnet.environment[each.key].id
  network_security_group_id = azurerm_network_security_group.environment[each.key].id
}
