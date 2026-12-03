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
# The layout of the /21, by /24: .0 and .1 free, .2 snet-pe, .3 snet-runner, .4 free, .5
# snet-front, .6 snet-app, .7 snet-workers. The last three are where the module would put them on
# a network it builds itself (its docs/networking.md, "The environment subnets"). The install runs
# no runtime environment (install/main.tf, retire_runtime_environment), so from module 0.27.0 it
# needs no runtime subnet; an earlier template put snet-aca, a /23, at .0 and .1.

locals {
  pe_prefix     = cidrsubnet(var.address_space, 24 - tonumber(split("/", var.address_space)[1]), 2)
  runner_prefix = cidrsubnet(var.address_space, 24 - tonumber(split("/", var.address_space)[1]), 3)

  # The front, app and workers Container Apps environments (module 0.25.0 and later, ADR 0120).
  environment_prefixes = {
    for name, index in { front = 5, app = 6, workers = 7 } :
    name => cidrsubnet(var.address_space, 24 - tonumber(split("/", var.address_space)[1]), index)
  }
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
  address_space       = [var.address_space]
  tags                = var.tags
}

resource "azurerm_subnet" "private_endpoints" {
  name                 = "snet-pe"
  resource_group_name  = azurerm_resource_group.network.name
  virtual_network_name = azurerm_virtual_network.install.name
  address_prefixes     = [local.pe_prefix]
}

resource "azurerm_subnet" "runner" {
  name                 = "snet-runner"
  resource_group_name  = azurerm_resource_group.network.name
  virtual_network_name = azurerm_virtual_network.install.name
  address_prefixes     = [local.runner_prefix]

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
      subnetId   = azurerm_subnet.runner.id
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
