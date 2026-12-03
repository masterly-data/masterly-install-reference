output "private_endpoints_subnet_id" {
  value       = azurerm_subnet.private_endpoints.id
  description = "The private-endpoint subnet."
}

output "environment_subnet_ids" {
  value       = { for name, subnet in azurerm_subnet.environment : name => subnet.id }
  description = "The front, app and workers environment subnets, by name. install/ looks them up by name; this output is for reading."
}

output "runner_subnet_id" {
  value       = var.create_runner_subnet ? azurerm_subnet.runner[0].id : null
  description = "Where the runner that applies install/ runs. Null with create_runner_subnet = false."
}

output "subnet_prefixes" {
  value       = { for name, prefix in local.prefixes : name => prefix if prefix != null }
  description = "Each subnet's address prefix, by name: private_endpoints, runner, front, app and workers."
}

output "network_settings_id" {
  value       = var.github_business_id == null ? null : azapi_resource.github_network_settings[0].output.tags.GitHubId
  description = "With github_business_id set: the value to paste into a GitHub hosted compute network configuration (Settings, Hosted compute networking). Null otherwise."
}
