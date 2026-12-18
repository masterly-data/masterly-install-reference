# Values marked (bundle) come from your Masterly install bundle. Values marked (secret) reach
# Terraform only as TF_VAR_<name>: in CI from the GitHub Environment's secrets, on a laptop
# from your shell. Never put a secret in terraform.tfvars, which is committed.

variable "subscription_id" {
  type        = string
  description = "The Azure subscription this Install lands in. The same as in ../network."
}

variable "install" {
  type        = string
  description = "This Install's short name. Must match ../network, whose resource names it looks up."
  default     = "prod"
}

variable "org_id" {
  type        = string
  description = "Your Masterly Organization id (bundle). The licence's `sub` claim must match it."
}

variable "org_name" {
  type        = string
  description = "Display name for the Organization."
}

variable "location" {
  type        = string
  description = "Azure region. The same as ../network."
  default     = "swedencentral"
}

variable "masterly_region" {
  type        = string
  description = "Data-residency geo for this install, e.g. \"eu\". Must be allowed by the licence."
  default     = "eu"
}

variable "release_channel" {
  type        = string
  description = "Which release of the pinned module version the images come from: \"stable\" (the pair it was released against) or \"previous\" (the newest older release with no known issue). Changing it on a running install rolls nothing; see the module's Upgrades documentation."
  default     = "stable"
}

variable "registry_username" {
  type        = string
  description = "Registry pull credential, username (bundle): the pull token's name. Not a secret, so it is a GitHub Environment variable; the module treats the credential as sensitive either way."
}

variable "registry_password" {
  type        = string
  sensitive   = true
  description = "Registry pull credential, password (bundle, secret)."
}

variable "license_token" {
  type        = string
  sensitive   = true
  description = "The signed licence JWT: the install bundle's initial_license_jwt (secret). The module checks its shape at plan (three base64url segments, no whitespace) and names the bundle field if it is wrong; trim a value read from a file."
}

variable "license_public_jwk" {
  type        = string
  description = "The licence issuer's public key, the contents of license-issuer.jwk.json (bundle). Public, so a GitHub Environment variable, not a secret; kept out of the repository anyway so that no key-shaped file is ever committed."
}

variable "ingress_allowed_cidrs" {
  type        = list(string)
  description = "Who may reach the frontend and ca-edge: your users' and your SDK and MCP clients' public addresses, as CIDRs. Both are refused to everyone else. Required and never empty: an empty list would mean unrestricted, and the module refuses ca-edge with it."

  validation {
    condition     = length(var.ingress_allowed_cidrs) > 0 && alltrue([for c in var.ingress_allowed_cidrs : can(cidrnetmask(c))])
    error_message = "ingress_allowed_cidrs must list at least one CIDR, such as \"203.0.113.0/24\": an empty list would publish the install to everyone."
  }
}

variable "plan_identity_object_id" {
  type        = string
  description = "Object id of this Install's plan identity: the principal id of a user-assigned managed identity, or the object id of an app registration's service principal (its Enterprise application, not the registration itself). The module grants it Key Vault Secrets User on the install's vault, so that pull-request plans can refresh the vault's secrets after the first apply."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.plan_identity_object_id))
    error_message = "plan_identity_object_id must be an Entra object id, a UUID."
  }
}

variable "oidc_tenant_id" {
  type        = string
  description = "Directory (tenant) id of your identity provider."
}

variable "oidc_client_id" {
  type        = string
  description = "Application (client) id of the app registration for Masterly's sign-in."
}

variable "oidc_client_secret" {
  type        = string
  sensitive   = true
  description = "Client secret of that app registration (secret)."
}

variable "builtin_auth_client_id" {
  type        = string
  description = "Application (client) id of the app registration the platform sign-in gate (builtin_auth) signs users in with, in lower case. It may be the sign-in registration above or one of its own; either way it needs https://<frontend host>/.auth/login/aad/callback as a Web redirect URI and ID tokens enabled."
}

variable "builtin_auth_client_secret" {
  type        = string
  sensitive   = true
  description = "Client secret of builtin_auth_client_id's registration (secret)."
}

variable "oidc_redirect_uri" {
  type        = string
  description = "Optional. The sign-in callback. Null: the module derives https://<frontend_url host>/api/auth/callback in the same apply. Set it only when users reach the frontend through another host, such as an Application Gateway."
  default     = null
}

variable "trusted_issuer" {
  type = object({
    api = object({
      scope    = optional(string)
      app_role = string
    })
    mcp = object({
      audience = string
      scope    = string
      app_role = string
    })
  })
  description = "Optional. Trust your Entra tenant's access tokens, so service accounts can be bound to your own Entra clients: the REST API's app role and, optionally, its delegated scope (left out, no person's token from your tenant passes), and the MCP server's application (client) ID, scope and app role. Null (the default) trusts no external token, and no service account can be created. See the module's docs/identity.md, \"Trusted issuer\"."
  default     = null
}

variable "initial_owner_email" {
  type        = string
  description = "The address that becomes the first Owner on first sign-in. One you can sign in as."
}

variable "breakglass_secret_hash" {
  type        = string
  sensitive   = true
  default     = null
  description = "Optional (secret). A salted Argon2id value minted inside the api image with `python -m masterly_app.core.breakglass_credential`. Null leaves break-glass off."
}

variable "external_database_url" {
  type        = string
  sensitive   = true
  default     = null
  description = "Optional (secret). Your own Postgres. Null uses the module's starter server in this subscription."
}

variable "alert_email" {
  type        = string
  description = "Receives the install's alerts. A production plan without a notification target is refused."
}

variable "tags" {
  type        = map(string)
  default     = {}
  description = "Tags on every resource the module creates. Include any your Azure Policy requires."
}
