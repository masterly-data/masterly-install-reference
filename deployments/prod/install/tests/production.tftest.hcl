# A plan of this root against mock providers: no Azure, no credentials, safe on a fork.
#
# What it proves: the module accepts this root's inputs in mode = "production". The module
# refuses a production plan with any required input missing, so a module upgrade that adds a
# requirement fails here, in the pull request that bumps the version, and not at your first
# real plan. What it cannot prove: anything Azure decides (quota, policy, names, the vault
# firewall). Only a real plan and apply cover those (README.md, "Status").

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id = "00000000-0000-0000-0000-000000000000"
      object_id = "00000000-0000-0000-0000-000000000000"
    }
  }
}
mock_provider "azapi" {}
mock_provider "random" {}

variables {
  # Every input this root reads from terraform.tfvars, with well-formed stand-ins for its
  # REPLACE placeholders, so that no placeholder or local edit there can break these runs.
  install                 = "prod"
  location                = "swedencentral"
  masterly_region         = "eu"
  plan_identity_object_id = "11111111-1111-1111-1111-111111111111"
  subscription_id         = "00000000-0000-0000-0000-000000000000"
  org_id                  = "org_template_test"
  org_name                = "Template test"
  oidc_tenant_id          = "00000000-0000-0000-0000-000000000000"
  oidc_client_id          = "00000000-0000-0000-0000-000000000000"
  builtin_auth_client_id  = "00000000-0000-0000-0000-000000000000"
  initial_owner_email     = "owner@example.com"
  alert_email             = "alerts@example.com"
  ingress_allowed_cidrs   = ["203.0.113.0/24"]

  registry_username = "test"
  registry_password = "test"
  # The module checks the shape at plan: three base64url segments. Not a real licence.
  license_token              = "eyJhbGciOiJFZERTQSJ9.eyJ0ZXN0Ijp0cnVlfQ.c2lnbmF0dXJl"
  license_public_jwk         = "{}"
  oidc_client_secret         = "test"
  builtin_auth_client_secret = "test"
}

override_data {
  target = data.azurerm_subnet.private_endpoints
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-masterly-prod-network/providers/Microsoft.Network/virtualNetworks/vnet-masterly-prod/subnets/snet-pe"
  }
}

override_data {
  target = data.azurerm_subnet.environment["front"]
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-masterly-prod-network/providers/Microsoft.Network/virtualNetworks/vnet-masterly-prod/subnets/snet-front"
  }
}

override_data {
  target = data.azurerm_subnet.environment["app"]
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-masterly-prod-network/providers/Microsoft.Network/virtualNetworks/vnet-masterly-prod/subnets/snet-app"
  }
}

override_data {
  target = data.azurerm_subnet.environment["workers"]
  values = {
    id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-masterly-prod-network/providers/Microsoft.Network/virtualNetworks/vnet-masterly-prod/subnets/snet-workers"
  }
}

run "production_plan_is_accepted" {
  command = plan

  # The install is retired from its first apply: no runtime environment, so nothing to reach
  # outside the VNet from one.
  assert {
    condition     = !contains(keys(output.outbound_allowlist), "aca")
    error_message = "A new install must have no runtime environment (aca-<prefix>): every workload starts in front, app or workers."
  }
}

# The commented trusted_issuer in terraform.tfvars, uncommented: the module accepts it with
# this root's oidc_* wiring (one tenant, that tenant's keys).
run "trusted_issuer_is_accepted" {
  command = plan

  variables {
    trusted_issuer = {
      api = { app_role = "Masterly.Service" }
      mcp = { audience = "22222222-2222-2222-2222-222222222222", scope = "mcp.access", app_role = "Masterly.Mcp" }
    }
  }
}

run "plan_identity_object_id_must_be_a_uuid" {
  command = plan

  variables {
    plan_identity_object_id = "plan-identity"
  }

  expect_failures = [var.plan_identity_object_id]
}
