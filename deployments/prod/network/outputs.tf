output "private_endpoints_subnet_id" {
  value       = azurerm_subnet.private_endpoints.id
  description = "The private-endpoint subnet."
}

output "environment_subnet_ids" {
  value       = { for name, subnet in azurerm_subnet.environment : name => subnet.id }
  description = "The front, app and workers environment subnets, by name. install/ looks them up by name; this output is for reading."
}

output "runner_subnet_id" {
  value       = azurerm_subnet.runner.id
  description = "Where the runner that applies install/ runs."
}

output "network_settings_id" {
  value       = var.github_business_id == null ? null : azapi_resource.github_network_settings[0].output.tags.GitHubId
  description = "With github_business_id set: the value to paste into a GitHub hosted compute network configuration (Settings, Hosted compute networking). Null otherwise."
}
