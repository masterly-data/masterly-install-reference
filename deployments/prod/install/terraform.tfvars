# Non-secret values only. Committed. Secrets are TF_VAR_* (README.md, "GitHub setup").
subscription_id = "00000000-0000-0000-0000-000000000000" # REPLACE
install         = "prod"
location        = "swedencentral"
masterly_region = "eu"

org_id         = "REPLACE" # from your install bundle
org_name       = "REPLACE"
oidc_tenant_id = "00000000-0000-0000-0000-000000000000" # REPLACE
oidc_client_id = "00000000-0000-0000-0000-000000000000" # REPLACE
# The platform sign-in gate's registration, in lower case: the one above or one of its own.
builtin_auth_client_id = "00000000-0000-0000-0000-000000000000" # REPLACE
initial_owner_email    = "owner@example.com"                    # REPLACE
# The plan identity's object (principal) id: the module gives it read access to the vault.
plan_identity_object_id = "00000000-0000-0000-0000-000000000000" # REPLACE
alert_email             = "alerts@example.com"                   # REPLACE

# Who may reach the install: your users' and your SDK and MCP clients' public addresses.
ingress_allowed_cidrs = ["203.0.113.0/24"] # REPLACE

# oidc_redirect_uri is derived from the frontend's address in the same apply. Set it only when
# users reach the frontend through another host, such as an Application Gateway.

# Service accounts (the SDK's and MCP clients' identities) need your tenant trusted. Uncomment
# with your registrations' values: each scope's name and app role's value as Entra puts them in
# a token, and the MCP server's application (client) id. The module's docs/identity.md,
# "Trusted issuer", lists what to register.
# trusted_issuer = {
#   api = { app_role = "REPLACE" } # the REST API registration's app role value
#   mcp = {
#     audience = "00000000-0000-0000-0000-000000000000" # REPLACE: the MCP server's client id
#     scope    = "REPLACE"                              # its scope's name, not the api:// URI
#     app_role = "REPLACE"                              # its app role's value
#   }
# }

tags = {
  owner = "REPLACE"
}
