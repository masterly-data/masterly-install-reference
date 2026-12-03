# Non-secret values only. Committed.
subscription_id = "00000000-0000-0000-0000-000000000000" # REPLACE
install         = "prod"
location        = "swedencentral"
address_space   = "10.20.0.0/21"

# github_business_id = "123456" # for GitHub-hosted runners with Azure private networking

# Azure DevOps only: "Microsoft.DevOpsInfrastructure/pools" for Managed DevOps Pools, or
# "Microsoft.App/environments" for a Container Apps job agent (docs/azure-devops.md, step 4).
# runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"

tags = {
  owner = "REPLACE"
}
