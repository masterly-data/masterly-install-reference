# Masterly install reference

The starting point for the repository that runs a self-hosted Masterly install on Azure. Create a
repository from it (**Use this template** on GitHub, or import it into Azure Repos) and fill in a
few values. You get:

- two Terraform roots per Install, using the published module
  [`masterly-data/masterly/azurerm`](https://registry.terraform.io/modules/masterly-data/masterly/azurerm)
  at an exact version, in `mode = "production"`;
- a plan on every pull request and an apply on merge, using OIDC to Azure (no Azure secret is
  stored), with every apply behind an approval;
- module upgrades as pull requests.

It runs on GitHub Actions (this README) or on Azure Pipelines
([docs/azure-devops.md](docs/azure-devops.md)). The full walkthrough, from Azure prerequisites to
first sign-in, is at
[masterlydata.com/docs/self-hosted](https://masterlydata.com/docs/self-hosted/deploy/).

## Status

Every pull request checks formatting and validates both roots. It also plans `install/` against
mock providers, so a module version that needs a new input fails here first. As of 2026-12-17, neither
the GitHub workflows nor the Azure Pipelines have applied an install to Azure, so plan your first
install with Masterly alongside. This line will say when each of them has.

**Module 0.29.0 is due shortly (as of 2026-12-18).** It is the next published version after 0.27.0
(0.28.0 was never published), and with it the first install takes one apply instead of two.
[Pull request #12](https://github.com/masterly-data/masterly-install-reference/pull/12) moves this
repository to it as soon as it is on the Terraform Registry. Until then:

- **Do now; nothing here changes with 0.29.0:** "What you need", "Before the first apply" (the
  preflight, the state storage account, the plan and apply identities), "GitHub setup", "The
  runner", and pull request 1 of "The first install", the `network/` root.
- **You may plan `install/`** against the 0.27.0 this branch pins, to check your inputs and
  permissions. **Do not apply it.** Wait for 0.29.0, then plan again and apply.
- The inputs 0.29.0 adds are optional. #12's README lists them, if you want to gather them early.
  Run the preflight again from the 0.29.0 module before you apply.

## What you need

Collect these before you start. The second column says where each one goes. CI variables and
secrets are listed for GitHub; on Azure DevOps they go in the variable groups instead.

**Decisions**

| Decision | Choices | Where |
|---|---|---|
| CI host | GitHub Actions or Azure DevOps | Which directory you use: `.github/` or `.azure-pipelines/` |
| Runner inside the network | GitHub-hosted with private networking (GitHub Team or Enterprise Cloud), or an ephemeral self-hosted runner. On Azure DevOps: Managed DevOps Pools or a one-job agent | [The runner](#the-runner) |
| Network | This repository's `network/`, or subnets your platform team owns | [Why two roots](#layout) |
| Region and data residency | An Azure region, and the geo your licence allows (`eu`) | `location`, `masterly_region` |
| Database | The module's own Postgres, or your own | `TF_VAR_EXTERNAL_DATABASE_URL`, left out for the module's own |
| Break-glass sign-in | Off, or on | `TF_VAR_BREAKGLASS_SECRET_HASH`, left out for off |
| Who can reach the install | Your users' and clients' public IPv4 CIDRs. The module refuses a list that admits every address, such as `0.0.0.0/0` | `ingress_allowed_cidrs` |
| Size and resilience | Postgres size and zone-redundant HA are set in `install/main.tf`. Zone-redundant environments are off; decide before the first apply, because Azure sets them only at creation | `postgres_sku_name`, `postgres_zone_redundant_ha` and `environment_zone_redundant` in `install/main.tf` |
| People | Who approves applies, and who may open pull requests | The apply Environment, and repository access |

**From Azure**

| Value | Goes in |
|---|---|
| Tenant id and subscription id | `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, and `subscription_id` in both `terraform.tfvars` |
| State storage account: resource group and name | `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT` |
| Client ids of the plan and apply identities, per Install | `AZURE_CLIENT_ID` on each Environment |
| The plan identity's object (principal) id, per Install | `plan_identity_object_id` in `install/terraform.tfvars` |
| A free address space: a `/21`, or less (such as a `/24` and a `/28`) with each subnet placed | `address_space` and the subnet prefixes in `network/terraform.tfvars` |
| Your GitHub organization's or enterprise's databaseId, only for GitHub-hosted private networking | `github_business_id` |
| The tags your Azure Policy requires | `tags` in both `terraform.tfvars` |

**From your identity provider (Microsoft Entra ID)**

| Value | Goes in |
|---|---|
| Directory (tenant) id | `oidc_tenant_id` |
| The sign-in app registration's client id and secret | `oidc_client_id`, `TF_VAR_OIDC_CLIENT_SECRET` |
| The platform sign-in gate's client id (lower case) and secret: the same registration or its own | `builtin_auth_client_id`, `TF_VAR_BUILTIN_AUTH_CLIENT_SECRET` |
| The first Owner's email address, one you can sign in as | `initial_owner_email` |
| For service accounts (the SDK's and MCP clients' identities): the REST API registration's app role, and the MCP server registration's client id, scope and app role. Without them no service account can be created | `trusted_issuer` in `install/terraform.tfvars` |

**From your Masterly install bundle**

| Value | Goes in |
|---|---|
| Organization id | `org_id` |
| Registry pull token: name and password | `REGISTRY_USERNAME`, `TF_VAR_REGISTRY_PASSWORD` |
| Licence token: the bundle's `initial_license_jwt`, exactly, with no surrounding whitespace. The plan refuses a value that is not a JWT | `TF_VAR_LICENSE_TOKEN` |
| `license-issuer.jwk.json` | `LICENSE_PUBLIC_JWK` |

**Your own**

| Value | Goes in |
|---|---|
| The Install's short name | `install` in both `terraform.tfvars` (`prod`) |
| Your organization's display name | `org_name` |
| An address for the install's alerts | `alert_email` |

## Layout

```text
deployments/prod/      one directory per Install; copy it for nonprod
  network/             the VNet and its subnets; applied first, from anywhere
  install/             the Masterly module; applied from inside that network
.github/workflows/     validate, plan (pull requests), apply (merge to main), terraform (one root),
                       workflow-hardening (zizmor)
.azure-pipelines/      the same on Azure Pipelines, plus module-upgrade and the list of Installs
scripts/               helpers the workflows and pipelines call; each has --selftest
docs/azure-devops.md   the Azure DevOps setup
AGENTS.md              guidance for coding agents; CLAUDE.md imports it
```

**Why two roots.** In production the install's Key Vault has no public endpoint, and Terraform
writes the install's secrets into it. So `install/` must be applied from inside the install's
network. `network/` creates that network, including a subnet for the runner, and touches no vault.
Given a `/21`, it places every subnet. Given less, such as a `/24` and a `/28`, list both CIDRs and
set each subnet's prefix, as the commented example in `network/terraform.tfvars` does. With the
runner in another network, set `create_runner_subnet = false`.

If your platform team already owns the network, delete `network/`. Then point the
`data "azurerm_subnet"` blocks in `install/main.tf` at your subnets:

- one subnet for private endpoints;
- front, app and workers subnets, each `/27` or larger, delegated to
  `Microsoft.App/environments`, with the inbound rules `network/main.tf` gives them.

The `outbound_allowlist` output lists what each subnet must reach outside the network. See the
module's [networking guide](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/networking.md).

**Behind a hub.** The module supports private ingress and egress through a hub firewall, but this
template doesn't expose either yet. Two constraints to plan for:

- Route the environment subnets' `0.0.0.0/0` to a firewall only with an internal front
  environment. The module doesn't offer forced tunnelling with public ingress, because replies to
  internet clients may not leave the way they came in.
- With an internal front environment, clients behind the hub can resolve `frontend_url` only if
  the environment's private DNS zone is linked to the hub's network. The module's
  `private_dns_zone_links` input makes that link.

A firewall built before the install can take Masterly's control-plane hosts and the Container Apps
platform's from the module's `egress-hosts` submodule
(`masterly-data/masterly/azurerm//modules/egress-hosts`), the same list `outbound_allowlist` is
built from.

## Before the first apply

Do these once, from a laptop with the Azure CLI:

1. **Check the subscription.** Run the module's
   [preflight](https://masterlydata.com/docs/self-hosted/install/#before-the-first-apply) from a
   clone of the module at the version `install/main.tf` pins. Set `--principal` to the apply
   identity, and `--oidc-client-id` to `oidc_client_id`: it checks the sign-in registration
   against the module's
   [Entra registration checklist](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/identity.md#the-entra-registration-checklist) and prints the
   fix for each missing setting.
2. **Create the state storage account.** Use one container for every root, with the keys
   `<install>-network.tfstate` and `<install>-install.tfstate`. State holds the install's secrets
   in plaintext, so treat the account as a secrets store.
3. **Create two identities per Install**, each with a federated credential for this repository:

   | Identity | GitHub subject | Azure roles |
   |---|---|---|
   | plan | `repo:<owner>/<repo>:environment:prod-plan` | Reader on the subscription; Storage Blob Data Reader on the state container. `install/` grants it Key Vault Secrets User on the install's vault, from `plan_identity_object_id` |
   | apply | `repo:<owner>/<repo>:environment:prod-apply` | Contributor and User Access Administrator on the subscription; Storage Blob Data Contributor on the state container |

   The apply identity needs `Microsoft.Authorization/roleDefinitions/write`, because the module
   defines narrow roles of its own. User Access Administrator and Owner have it; Role Based Access
   Control Administrator does not.

   If a pull-request plan fails with `AuthorizationFailed` on a `.../list.../action`, grant just
   that action to the plan identity through a custom role. Never grant it Contributor.

   On Azure DevOps, the federated credentials come from the service connections instead.

## What a pull request can reach

Terraform can run code during a plan. So a plan runs whatever the pull request's author wrote,
with the plan identity. That code can **read**:

- every bundle secret;
- the state;
- the install's Key Vault secrets;
- the subscription.

It cannot apply, change Azure resources, write state or reach the apply identity, as long as each
runner takes one job and is then discarded. So:

- Limit who can open pull requests to the people you would trust with those secrets.
- Use ephemeral runners only.
- For a stricter line, add required reviewers to the plan Environment too.

## GitHub setup

- **Environments.** Create `prod-plan` with no reviewers. Create `prod-apply` with required
  reviewers and `main` as its only deployment branch.
- **Branch protection on `main`.** Require pull requests and the `validate` and `plan` checks. As a
  backstop, the apply job also refuses a commit that no pull request carried.
- **Variables**, on both Environments:
  - `AZURE_CLIENT_ID`: that Environment's identity;
  - `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID`;
  - `TFSTATE_RESOURCE_GROUP` and `TFSTATE_STORAGE_ACCOUNT`;
  - `REGISTRY_USERNAME`, from the install bundle;
  - `LICENSE_PUBLIC_JWK`, the contents of the bundle's `license-issuer.jwk.json`.
- **Secrets**, on both Environments: `TF_VAR_REGISTRY_PASSWORD`, `TF_VAR_LICENSE_TOKEN`,
  `TF_VAR_OIDC_CLIENT_SECRET` and `TF_VAR_BUILTIN_AUTH_CLIENT_SECRET`. Optionally, also
  `TF_VAR_BREAKGLASS_SECRET_HASH` and `TF_VAR_EXTERNAL_DATABASE_URL`.
- **Repository variable `MASTERLY_RUNNER`**: the runner label for `install/`. With several
  Installs in different networks, set `MASTERLY_RUNNER_<INSTALL>` per Install instead.

## The runner

`install/` is planned and applied from the `snet-runner` subnet that `network/` creates. Use one
of these:

- **GitHub-hosted runners with Azure private networking** (GitHub Team or Enterprise Cloud). Set
  `github_business_id` in `network/terraform.tfvars` and apply `network/`. Then use its
  `network_settings_id` output to create a hosted compute network configuration and a runner group
  ([GitHub's guide](https://docs.github.com/en/organizations/managing-organization-settings/configuring-private-networking-for-github-hosted-runners-in-your-organization)).
- **An ephemeral self-hosted runner**, registered with `--ephemeral` or run as a Container Apps
  job. Register it to this repository only. It needs `bash`, `python3`, `unzip` and `git`.

Before every `install/` plan and apply, the job stops if none of the runner's addresses is inside
`network/`'s `address_space`. For a runner in a peered network, set `MASTERLY_RUNNER_NETWORKS`
(or `MASTERLY_RUNNER_NETWORKS_<INSTALL>`) to its CIDRs, comma-separated, and
`create_runner_subnet = false` in `network/terraform.tfvars`. That check covers the
address range only: the runner must also resolve the vault's private endpoint.

## The first install

1. **Pull request 1.** Fill in `deployments/prod/network/terraform.tfvars`, merge, and approve the
   apply. Then set up the runner.
2. **Pull request 2.** Fill in `deployments/prod/install/terraform.tfvars`, review the plan, and
   merge. A first apply takes a while; the module's
   [operations guide](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/operations.md) says what makes it wait and how to recover a resource
   left in Azure but not in state.
3. **Register sign-in.** Take the host from the `frontend_url` output and register two callbacks:
   - `https://<host>/api/auth/callback`, for the application;
   - `https://<host>/.auth/login/aad/callback`, as a Web redirect URI with ID tokens enabled, on
     `builtin_auth_client_id`'s registration, for the platform sign-in gate.

   The module's [Entra registration checklist](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/identity.md#the-entra-registration-checklist)
   lists the rest, each with what the install shows when it is missing. Run the preflight again
   with `--oidc-client-id` and `--frontend-host <host>` to check both callbacks.

   The install already uses the first one: the module derives it in the same apply, so there is
   no second apply. Set `oidc_redirect_uri` only if users reach the frontend through another
   host, such as an Application Gateway.
4. **Sign in** as `initial_owner_email`, and continue with
   [first sign-in and configuration](https://masterlydata.com/docs/self-hosted/deploy/#step-7--first-sign-in-and-the-license).

## Upgrades

Dependabot opens a pull request for each new module version. On Azure DevOps,
`masterly-module-upgrade` does. Before you merge one:

1. Read the module's
   [CHANGELOG](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/CHANGELOG.md)
   for every version in between.
2. Make the changes it asks for in the same pull request.
3. Upgrade non-production first.

GitHub gives the run of a Dependabot pull request Dependabot secrets only. If its plan stops for a
missing secret, add the plan's secrets as Dependabot secrets under the same names. `validate`
needs no secrets, so it runs either way.

The module chooses the images, so the roots name none. Rolling the running apps to a new image is
a [separate step](https://masterlydata.com/docs/self-hosted/install/#upgrades).

## Another Install

Copy `deployments/prod/` to `deployments/nonprod/` and change `install` in both
`terraform.tfvars` files. Give the new network its own `address_space`. Create `nonprod-plan` and
`nonprod-apply` Environments, with identities of their own. Each Install has its own state,
module version and approvals.

## Rules

- Never commit a secret or the install bundle. `terraform.tfvars` holds non-secret values only.
- Keep the module at an exact registry version: never a range, a branch, a local path or a copy.
- Never apply from a laptop to an Install that the pipeline owns.
- If a plan or apply fails at the Key Vault, the runner is outside the network. Fix the runner,
  not the firewall.
- This repository holds no Masterly configuration and no master data. Configuration lives in a
  separate GitOps repository.

## Checks you can run locally

These need no Azure access and no secrets. They do reach `registry.terraform.io`,
`releases.hashicorp.com`, `github.com`, `raw.githubusercontent.com` and
`release-assets.githubusercontent.com`, for the module, the providers and the module's release
manifest:

```bash
terraform fmt -check -recursive
for r in deployments/*/network deployments/*/install; do terraform -chdir=$r init -backend=false && terraform -chdir=$r validate; done
terraform -chdir=deployments/prod/install test
terraform -chdir=deployments/prod/network test
for s in check_template_pin changed_installs check_runner_network ado_installs ado_apply_guard ado_plan_comment ado_module_upgrade; do python3 scripts/$s.py --selftest; done
python3 scripts/check_template_pin.py && python3 scripts/ado_installs.py check
```

## Security

Report a vulnerability as [SECURITY.md](SECURITY.md) describes, never in a public issue.
Licensed under Apache-2.0.
