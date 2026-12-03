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

# Apply 1: leave as is. Apply 2: https://<frontend_url host>/api/auth/callback
oidc_redirect_uri = "https://redirect-not-yet-known.invalid/api/auth/callback"

tags = {
  owner = "REPLACE"
}
