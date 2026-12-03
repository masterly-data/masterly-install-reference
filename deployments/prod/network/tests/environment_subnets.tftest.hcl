# Plans of this root against mock providers: no Azure, no credentials, safe on a fork.
#
# What it proves: the front, app and workers environment subnets land at .5, .6 and .7 of the
# default /21, clear of snet-pe and snet-runner, or at the prefixes given for a smaller
# allocation such as a /24 and a /28, and a prefix missing, outside address_space or too small is
# refused at plan; each is delegated to Container Apps;
# and each NSG carries the module's baseline (docs/networking.md, "The environment subnets"):
# the front admits the internet on the ingress ports, the app admits only the front subnet, the
# workers admit no caller, and no rule anywhere admits VirtualNetwork. What it cannot prove:
# anything Azure decides when the subnets and groups are created.

mock_provider "azurerm" {}
mock_provider "azapi" {}

variables {
  # Every input this root reads from terraform.tfvars, so that no edit there can break these runs.
  subscription_id = "00000000-0000-0000-0000-000000000000"
  install         = "prod"
  location        = "swedencentral"
  address_space   = ["10.20.0.0/21"]
}

run "environment_subnets" {
  command = plan

  assert {
    condition = (
      azurerm_subnet.environment["front"].address_prefixes[0] == "10.20.5.0/24" &&
      azurerm_subnet.environment["app"].address_prefixes[0] == "10.20.6.0/24" &&
      azurerm_subnet.environment["workers"].address_prefixes[0] == "10.20.7.0/24"
    )
    error_message = "The front, app and workers subnets must be the /24s at .5, .6 and .7 of the /21."
  }

  assert {
    condition = alltrue([
      for s in azurerm_subnet.environment :
      one(s.delegation).service_delegation[0].name == "Microsoft.App/environments"
    ])
    error_message = "Each environment subnet must be delegated to Microsoft.App/environments."
  }

  assert {
    condition = alltrue(flatten([
      for nsg in azurerm_network_security_group.environment : [
        for r in nsg.security_rule : r.source_address_prefix != "VirtualNetwork"
      ]
    ]))
    error_message = "No environment subnet may admit VirtualNetwork: it would admit every peered network."
  }

  assert {
    condition = alltrue([
      for nsg in azurerm_network_security_group.environment :
      length([for r in nsg.security_rule : r if r.source_address_prefix == "AzureLoadBalancer"]) == 1 &&
      length([for r in nsg.security_rule : r if r.access == "Deny" && r.priority == 4000]) == 1
    ])
    error_message = "Each environment NSG must admit AzureLoadBalancer and end in a deny at 4000."
  }

  assert {
    condition = (
      length([for r in azurerm_network_security_group.environment["app"].security_rule : r if r.access == "Allow" && r.priority == 100 && r.source_address_prefix == "10.20.5.0/24"]) == 1 &&
      length([for r in azurerm_network_security_group.environment["workers"].security_rule : r if r.priority == 100]) == 0 &&
      length([for r in azurerm_network_security_group.environment["front"].security_rule : r if r.priority == 100 && r.source_address_prefix == "Internet"]) == 1
    )
    error_message = "The app subnet must admit only the front subnet, the workers subnet no caller, and the front subnet the internet."
  }
}

# The module's worked layout for a /24 and a /28 (its docs/networking.md, "A /24 and a /28"), with
# the free fourth /26 as the runner subnet.
run "a_24_and_a_28" {
  command = plan

  variables {
    address_space                   = ["10.40.0.0/24", "10.40.1.0/28"]
    front_subnet_prefix             = "10.40.0.0/26"
    app_subnet_prefix               = "10.40.0.64/26"
    workers_subnet_prefix           = "10.40.0.128/26"
    runner_subnet_prefix            = "10.40.0.192/26"
    private_endpoints_subnet_prefix = "10.40.1.0/28"
  }

  assert {
    condition     = toset(azurerm_virtual_network.install.address_space) == toset(["10.40.0.0/24", "10.40.1.0/28"])
    error_message = "The VNet must take every address_space CIDR."
  }

  assert {
    condition = (
      azurerm_subnet.environment["front"].address_prefixes[0] == "10.40.0.0/26" &&
      azurerm_subnet.environment["app"].address_prefixes[0] == "10.40.0.64/26" &&
      azurerm_subnet.environment["workers"].address_prefixes[0] == "10.40.0.128/26" &&
      azurerm_subnet.runner[0].address_prefixes[0] == "10.40.0.192/26" &&
      azurerm_subnet.private_endpoints.address_prefixes[0] == "10.40.1.0/28"
    )
    error_message = "Each subnet must take the prefix it is given."
  }

  assert {
    condition     = length([for r in azurerm_network_security_group.environment["app"].security_rule : r if r.priority == 100 && r.source_address_prefix == "10.40.0.0/26"]) == 1
    error_message = "The app NSG must admit the front subnet at its given prefix."
  }
}

run "a_smaller_allocation_needs_every_prefix" {
  command = plan

  variables {
    address_space                   = ["10.40.0.0/24", "10.40.1.0/28"]
    private_endpoints_subnet_prefix = "10.40.1.0/28"
  }

  expect_failures = [azurerm_virtual_network.install]
}

run "refuses_a_prefix_outside_address_space" {
  command = plan

  variables {
    address_space                   = ["10.40.0.0/24", "10.40.1.0/28"]
    front_subnet_prefix             = "10.40.0.0/26"
    app_subnet_prefix               = "10.40.0.64/26"
    workers_subnet_prefix           = "10.40.0.128/26"
    runner_subnet_prefix            = "10.40.0.192/26"
    private_endpoints_subnet_prefix = "10.40.2.0/28"
  }

  expect_failures = [azurerm_virtual_network.install]
}

run "refuses_an_environment_subnet_smaller_than_a_27" {
  command = plan

  variables {
    address_space                   = ["10.40.0.0/24", "10.40.1.0/28"]
    front_subnet_prefix             = "10.40.0.0/28"
    app_subnet_prefix               = "10.40.0.64/26"
    workers_subnet_prefix           = "10.40.0.128/26"
    runner_subnet_prefix            = "10.40.0.192/26"
    private_endpoints_subnet_prefix = "10.40.1.0/28"
  }

  expect_failures = [azurerm_virtual_network.install]
}
