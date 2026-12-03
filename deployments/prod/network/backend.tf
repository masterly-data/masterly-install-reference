# This root's own state. The storage account must exist before `terraform init`; README.md,
# "Before the first apply", creates it. The values come from the CI variables (or your shell)
# at init time, so nothing here needs editing:
#
#   terraform init \
#     -backend-config="resource_group_name=$TFSTATE_RESOURCE_GROUP" \
#     -backend-config="storage_account_name=$TFSTATE_STORAGE_ACCOUNT" \
#     -backend-config="key=prod-network.tfstate"
#
# Export ARM_TENANT_ID and ARM_SUBSCRIPTION_ID first: the backend otherwise falls back to
# whichever directory `az login` last selected.
terraform {
  backend "azurerm" {
    container_name   = "state"
    use_azuread_auth = true
  }
}
