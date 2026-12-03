# Non-secret values only. Committed.
subscription_id = "00000000-0000-0000-0000-000000000000" # REPLACE
install         = "prod"
location        = "swedencentral"
address_space   = ["10.20.0.0/21"]

# An allocation smaller than a /21, such as a /24 and a /28: list both CIDRs and place every
# subnet. This is the module's worked layout (its docs/networking.md, "A /24 and a /28"), with the
# free fourth /26 as the runner subnet. Set create_runner_subnet = false instead of
# runner_subnet_prefix when the runner is outside this network.
# address_space                   = ["10.40.0.0/24", "10.40.1.0/28"]
# front_subnet_prefix             = "10.40.0.0/26"
# app_subnet_prefix               = "10.40.0.64/26"
# workers_subnet_prefix           = "10.40.0.128/26"
# runner_subnet_prefix            = "10.40.0.192/26"
# private_endpoints_subnet_prefix = "10.40.1.0/28"

# github_business_id = "123456" # for GitHub-hosted runners with Azure private networking

# Azure DevOps only: "Microsoft.DevOpsInfrastructure/pools" for Managed DevOps Pools, or
# "Microsoft.App/environments" for a Container Apps job agent (docs/azure-devops.md, step 4).
# runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"

tags = {
  owner = "REPLACE"
}
