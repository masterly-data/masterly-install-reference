terraform {
  required_version = ">= 1.10"

  required_providers {
    # Must admit the module's own provider floor (its versions.tf). scripts/check_template_pin.py
    # fails the build when it does not.
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.8"
    }
    # The module's other two providers, declared here so this root's lock file and its tests
    # name them by their real source (Azure/azapi, not a guessed hashicorp/azapi).
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.14"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

# azurerm 5 registers no resource providers on the subscription. Register the set the module
# needs once, before the first apply, with the module's preflight (README.md, "Before the
# first apply"), rather than turning on the provider's legacy registration of about sixty.
provider "azurerm" {
  subscription_id     = var.subscription_id
  storage_use_azuread = true
  features {}
}
