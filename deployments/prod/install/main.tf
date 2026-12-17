# One Masterly Install (ADR 0039) in mode = "production", joining the network that ../network
# created.
#
# mode = "production" is gated at PLAN time: the module refuses the plan unless every input
# below is wired, and names what is missing.
#
# This root must be applied from INSIDE the install's network (the runner subnet), because the
# Key Vault is private-endpoint-only in production and Terraform writes the install's secrets
# into it. README.md, "The runner", says how.

module "masterly" {
  # A published version, exact, never a range or a branch. Terraform does not lock module
  # versions (.terraform.lock.hcl covers providers only), so a range would let every fresh
  # `init` take a newer release. Upgrades arrive as Dependabot pull requests that change this
  # line; the module's CHANGELOG.md says what each version needs from you.
  #
  # PLACEHOLDER, NOT A RELEASE: this pull request waits for the next module version, the one
  # under "Unreleased" in the module's CHANGELOG. Its number is not decided yet. Replace 0.0.0
  # with that version once it is tagged and on the Terraform Registry; until then
  # scripts/check_template_pin.py fails on "not published", on purpose.
  source  = "masterly-data/masterly/azurerm"
  version = "0.0.0"

  mode = "production"

  org_id     = var.org_id
  install_id = var.install
  org_name   = var.org_name

  location        = var.location
  masterly_region = var.masterly_region
  allowed_regions = [var.masterly_region]

  # --- Network: join ../network (the module's hub-and-spoke topology) ---------------
  # The private endpoints' subnet and the three environment subnets below are the whole
  # network. A retired install has no runtime subnet, so aca_subnet_id is not set (module
  # 0.27.0 and later).
  private_endpoints_subnet_id = data.azurerm_subnet.private_endpoints.id

  # The front, app and workers Container Apps environments (ADR 0120), one subnet each. The
  # frontend and the edge run in front, the only environment callers reach; the api in app,
  # internal and reached only from front; the workers in workers, with no inbound caller.
  front_subnet_id   = data.azurerm_subnet.environment["front"].id
  app_subnet_id     = data.azurerm_subnet.environment["app"].id
  workers_subnet_id = data.azurerm_subnet.environment["workers"].id

  # A new install starts in the final placement, so it never has to move. An existing install
  # that runs every app in aca-<prefix> must NOT take these lines in one apply: it moves in the
  # four applies the module's docs/networking.md gives under "Retiring the runtime environment".
  workers_environment        = "workers"
  frontend_environment       = "front"
  edge_environment           = "front"
  api_environment            = "app"
  retire_runtime_environment = true

  # Zone redundancy for the three environments is off. Azure fixes it when it creates an
  # environment, so choose it before the first apply: with it on, also set frontend_min_replicas and
  # workers_min_replicas to 2, and keep postgres_zone_redundant_ha below (docs/networking.md,
  # "Zone redundancy").
  # environment_zone_redundant = true

  # Azure creates a resource group for each environment's load balancer and public IP, named
  # ME_<environment>_<resource group>_<location> and carrying none of your tags. If your Azure
  # Policy needs those groups' names before the apply (to exclude them from a required-tags
  # rule, say), name them here. Each must be a new group. Like zone redundancy, Azure fixes the
  # name at creation: set it before the first apply and never change it, because adding,
  # changing or removing an entry replaces that environment and every app in it.
  # environment_infrastructure_resource_group_names = {
  #   front   = "rg-masterly-prod-front-infra"
  #   app     = "rg-masterly-prod-app-infra"
  #   workers = "rg-masterly-prod-workers-infra"
  # }

  # --- Who can reach the install ---------------------------------------------------
  # The frontend (people) and ca-edge (the SDK and MCP clients) are published on this
  # allowlist. The module refuses ca-edge with an empty one, which would mean unrestricted, and
  # with one that admits every IPv4 address (0.0.0.0/0, or ranges that together cover it).
  # IPv4 only.
  ingress_allowed_cidrs = var.ingress_allowed_cidrs

  # The API hosts of the GitOps providers your Environments bind to, such as
  # "https://api.github.com" or "https://dev.azure.com". Each is listed in outbound_allowlist
  # for your egress firewall; it changes no app.
  # gitops_api_urls = ["https://api.github.com"]

  # ca-edge, the machine entry point: REST, SDK and MCP callers reach the api only through it.
  # {} takes the module's defaults: 10 MiB bodies, 600 requests per token and 1,800 per client
  # address per minute per replica, and the module's pinned Envoy image, pulled from Masterly's
  # registry with the same credential as the other apps (not from Docker Hub). Its URL is the
  # edge_url output.
  edge = {}

  # --- Images ---------------------------------------------------------------------
  # No image is named here: the module takes the pair its MANIFEST.json records for
  # release_channel, by digest, from Masterly's registry. It pulls with the registry
  # credential from your install bundle.
  registry_credential_mode = "token"
  registry_token = {
    username = var.registry_username
    password = var.registry_password
  }
  release_channel = var.release_channel

  # --- Licence --------------------------------------------------------------------
  license_token      = var.license_token
  license_public_jwk = var.license_public_jwk

  # --- Your identity provider -----------------------------------------------------
  identity_binding     = "oidc"
  oidc_client_id       = var.oidc_client_id
  oidc_client_secret   = var.oidc_client_secret
  oidc_audience        = var.oidc_client_id
  oidc_authority       = "https://login.microsoftonline.com/${var.oidc_tenant_id}/v2.0"
  oidc_allowed_issuers = "https://login.microsoftonline.com/${var.oidc_tenant_id}/v2.0"
  oidc_jwks_uri        = "https://login.microsoftonline.com/${var.oidc_tenant_id}/discovery/v2.0/keys"

  # Null (the default): the module derives https://<frontend_url host>/api/auth/callback in the
  # same apply, so the first install is one apply. Register that URI at
  # your IdP once the apply has finished; nothing reads it before a user signs in. Set it only
  # when users reach the frontend through another host, such as an Application Gateway.
  oidc_redirect_uri = var.oidc_redirect_uri

  # Service accounts (the SDK's and MCP clients' identities) are bound to your own Entra
  # clients, so they need your tenant trusted: without trusted_issuer no service account can be
  # created. Null trusts no external token. The module's docs/identity.md ("Trusted issuer")
  # lists the app roles and scopes to register; read it before you set this on an install that
  # already has service accounts made on an api older than v0.139.0, which stop working at the apply.
  trusted_issuer = var.trusted_issuer

  # --- The platform sign-in gate --------------------------------------------------
  # Container Apps built-in authentication with Entra ID on ca-frontend: a browser signs in at
  # the platform (may it reach the frontend at all?) before the application's own sign-in
  # (which member, which roles). Production requires it, or builtin_auth_opt_out with a
  # recorded reason. Like oidc_redirect_uri, its callback is known once the apply has finished: register
  # https://<frontend_url host>/.auth/login/aad/callback as a Web redirect URI on
  # builtin_auth_client_id's registration, with ID tokens enabled (README.md, "The first
  # install"). ca-api stays ungated (builtin_auth_api is off): it is internal, and reached only
  # from the front environment.
  builtin_auth = {
    tenant_id = var.oidc_tenant_id
    client_id = var.builtin_auth_client_id
  }
  builtin_auth_client_secret = var.builtin_auth_client_secret

  # --- First Owner and break-glass -----------------------------------------------
  initial_owner_email    = var.initial_owner_email
  breakglass_owner_email = var.initial_owner_email
  breakglass_secret_hash = var.breakglass_secret_hash

  # --- Durable stores (all required in production) --------------------------------
  enable_key_vault           = true
  key_vault_deployer_in_vnet = true
  # The plan identity reads the vault's secrets when a pull-request plan refreshes them.
  key_vault_secret_reader_object_ids = [var.plan_identity_object_id]

  enable_redis   = true
  redis_offering = "managed"

  # The Key Vault needs ca-workers (or worker pools): the module refuses enable_key_vault
  # without one, because only a workers process signs audit checkpoints.
  enable_workers     = true
  enable_service_bus = true

  # One DPoP key for every ca-frontend replica, kept in the Key Vault and rotated every 90 days.
  # Without it each replica makes its own, and a session started on one is refused on another
  # ("The DPoP proof's key is not the session's").
  enable_bff_dpop_key = true
  servicebus_sku      = "Premium"

  # --- Database: the module's starter server, in this subscription ----------------
  # Schema migrations run in the migrate job, caj-migrate, as its own identity: the only
  # Postgres administrator. ca-api and ca-workers connect as DML-only roles, so no app's
  # identity can change the schema (ADR 0120 §6). The module requires this choice in
  # production. The job runs in the workers environment, because this install has no runtime
  # environment. An existing install that migrates at start sets migrations = "start" until it
  # moves deliberately (the module's CHANGELOG, 0.27.0). With "start" and database_auth =
  # "entra", ca-workers runs as its own identity, and the plan refuses an api_image below
  # v0.147.0: roll ca-api to that release first (the module's CHANGELOG says how).
  migrations              = "job"
  migrate_job_environment = "workers"

  # Bring your own Postgres instead with external_database_url (the module's docs/data-plane.md).
  # A new starter server runs PostgreSQL 18; an existing one keeps the major version it runs
  # until you set postgres_version (the module's docs/data-plane.md, "Upgrading the PostgreSQL
  # major version").
  external_database_url = var.external_database_url
  postgres_sku_name     = "GP_Standard_D2ds_v5"
  # A synchronous standby in another availability zone: a zone failure loses no data. Optional
  # in production from module 0.26.0, and it doubles the server's cost; set false to run
  # without it, and a zone failure is recovered by a point-in-time restore instead.
  postgres_zone_redundant_ha = true
  # 14 days is production's floor on the module's own server: the module refuses fewer.
  postgres_backup_retention_days = 14

  # --- Scale ----------------------------------------------------------------------
  api_min_replicas      = 2
  api_max_replicas      = 3
  frontend_min_replicas = 1
  app_resources = {
    api = { cpu = 1, memory = "2Gi" }
  }

  alert_email = var.alert_email

  tags = var.tags
}

data "azurerm_subnet" "environment" {
  for_each = toset(["front", "app", "workers"])

  name                 = "snet-${each.key}"
  virtual_network_name = "vnet-masterly-${var.install}"
  resource_group_name  = "rg-masterly-${var.install}-network"
}

data "azurerm_subnet" "private_endpoints" {
  name                 = "snet-pe"
  virtual_network_name = "vnet-masterly-${var.install}"
  resource_group_name  = "rg-masterly-${var.install}-network"
}

output "frontend_url" {
  value       = module.masterly.frontend_url
  description = "Once the apply has finished: register https://<this host>/api/auth/callback at your IdP, and https://<this host>/.auth/login/aad/callback on builtin_auth_client_id's registration."
}

output "edge_url" {
  value       = module.masterly.edge_url
  description = "Where the SDK and MCP clients reach the install."
}

output "outbound_allowlist" {
  value       = module.masterly.outbound_allowlist
  description = "What each environment subnet must reach outside the VNet (destination, kind, protocol, ports, why), for your egress firewall. The module writes no outbound rule itself; its docs/networking.md, \"The outbound_allowlist output\", explains each entry."
}

output "deployment_stamp" {
  value       = module.masterly.deployment_stamp
  description = "What this install is: module version, release ring, capacity profile, add-ons, environments and database profile (ADR 0120 §8)."
}

output "resource_group_aca" {
  value       = module.masterly.resource_group_aca
  description = "The resource group holding the apps. Every upgrade and rollback command needs it."
}
