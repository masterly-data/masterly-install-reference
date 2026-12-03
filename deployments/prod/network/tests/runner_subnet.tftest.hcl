# Plans of this root against mock providers: no Azure, no credentials, safe on a fork.
#
# What it proves: the runner subnet takes the delegation each runner needs, and at most one.
# GitHub-hosted runners with private networking need GitHub.Network/networkSettings; Azure
# DevOps Managed DevOps Pools need Microsoft.DevOpsInfrastructure/pools; a Container Apps job
# agent needs Microsoft.App/environments; a VM needs none. What it cannot prove: anything Azure
# decides when the subnet is created.

mock_provider "azurerm" {}
mock_provider "azapi" {}

variables {
  # Every input this root reads from terraform.tfvars, so that no edit there can break these runs.
  subscription_id = "00000000-0000-0000-0000-000000000000"
  install         = "prod"
  location        = "swedencentral"
  address_space   = "10.20.0.0/21"
}

run "no_delegation_by_default" {
  command = plan

  assert {
    condition     = length(azurerm_subnet.runner.delegation) == 0
    error_message = "With neither input set, the runner subnet must carry no delegation."
  }
}

run "managed_devops_pools" {
  command = plan

  variables {
    runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"
  }

  assert {
    condition     = one(azurerm_subnet.runner.delegation).service_delegation[0].name == "Microsoft.DevOpsInfrastructure/pools"
    error_message = "runner_subnet_delegation must delegate the runner subnet to Managed DevOps Pools."
  }
}

run "container_apps_job_agent" {
  command = plan

  variables {
    runner_subnet_delegation = "Microsoft.App/environments"
  }

  assert {
    condition     = one(azurerm_subnet.runner.delegation).service_delegation[0].name == "Microsoft.App/environments"
    error_message = "runner_subnet_delegation must delegate the runner subnet to Container Apps."
  }
}

run "github_hosted_runners" {
  command = plan

  variables {
    github_business_id = "123456"
  }

  assert {
    condition     = one(azurerm_subnet.runner.delegation).service_delegation[0].name == "GitHub.Network/networkSettings"
    error_message = "github_business_id must delegate the runner subnet to GitHub."
  }
}

run "refuses_two_delegations" {
  command = plan

  variables {
    github_business_id       = "123456"
    runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"
  }

  expect_failures = [var.runner_subnet_delegation]
}

run "refuses_an_unknown_delegation" {
  command = plan

  variables {
    runner_subnet_delegation = "Microsoft.Web/serverFarms"
  }

  expect_failures = [var.runner_subnet_delegation]
}
