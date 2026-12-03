# Masterly install reference

The starting point for the repository that runs your self-hosted Masterly install on Azure.
Choose **Use this template** on GitHub (or import it into Azure Repos), fill in a few values, and
you have:

- the Terraform root configuration for one Install, consuming the published module
  [`masterly-data/masterly/azurerm`](https://registry.terraform.io/modules/masterly-data/masterly/azurerm)
  at an exact version, in `mode = "production"`;
- **plan on pull request** and **apply on merge**, with OIDC to Azure (no Azure secret stored),
  the plan posted on the pull request, and every apply behind an Environment you approve;
- **module upgrades as pull requests**.

It runs on **GitHub Actions** (sections 2 to 4) or on **Azure Pipelines** in Azure DevOps (section
[Azure DevOps](#azure-devops)), with the same two roots, the same two identities per Install and
the same gates.

**What is proven, and what is not.** Every pull request here checks formatting, validates both
roots, and plans `install/` in `mode = "production"` against mock providers, so a module version
that needs a new input fails here before it reaches you. Nothing in this repository has yet been
applied to Azure through its own workflows: the end-to-end run that will do that in real GitHub
Actions, on every module release candidate and once a week, is not running yet. Until it is, plan
your first install with Masterly alongside. The Azure DevOps pipelines are in the same position:
see [Status](#status-of-the-azure-devops-pipelines).

The full walkthrough, from Azure prerequisites to first sign-in, is at
**[masterlydata.com/docs/self-hosted](https://masterlydata.com/docs/self-hosted/deploy/)**.
This README covers what is specific to this repository.

## Layout

```text
deployments/
  prod/                 one directory per Install (ADR 0039); copy it for nonprod
    network/            the VNet and its six subnets; applied first, from anywhere
    install/            the Masterly module, joining that network; applied from inside it
.github/workflows/      GitHub Actions
  validate.yml          fmt, validate, a mock-provider plan, the module pin; no secrets
  plan.yml              plan on pull request, for each Install the change touches
  apply.yml             apply on merge to main, network/ before install/
  terraform.yml         one root, planned or applied; called by the two above
  workflow-hardening.yml  zizmor over these workflows, on every pull request; no secrets
.azure-pipelines/       Azure Pipelines (section "Azure DevOps")
  validate.yml          the same checks as validate.yml above; no secrets
  plan.yml              plan on pull request, for each Install the change touches
  apply.yml             apply on merge to main, network/ before install/
  module-upgrade.yml    daily: module upgrades as pull requests, in place of Dependabot
  installs.yml          the Installs the two pipelines above plan and apply
  templates/            one root's job and steps, and the pinned Terraform
scripts/
  changed_installs.py   which Installs a change touches, and which runner applies each
  check_template_pin.py the module version is published, and the images match it
  check_runner_network.py  install/ refuses a runner outside the install's network
  ado_*.py              the Azure pipelines' helpers: Install selection, the apply guard,
                        the plan comment, module upgrades
```

**Why two roots per Install.** In production the install's Key Vault has no public endpoint, and
Terraform writes the install's secrets into it. So whatever applies `install/` must run inside the
install's network, and that network has to exist first. `network/` creates it, with a subnet for
the runner. It touches no vault, so it applies from a GitHub-hosted runner.

If your platform team already owns the network, delete `network/`. Then change the
`data "azurerm_subnet"` blocks in `install/main.tf` to point at your subnets: a private-endpoint
subnet, and the front, app and workers environment subnets (each `/27` or larger, delegated to
`Microsoft.App/environments`, with the inbound rules `network/main.tf` gives them). No runtime
`/23` is needed: the install runs no runtime environment. Your runner needs to reach the
private-endpoint subnet. The `outbound_allowlist` output of `install/` lists what each subnet
must reach outside the network, for your egress firewall. See the module's
[network topologies](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/networking.md).

## 1. Before the first apply

Do these once, from a laptop with the Azure CLI. The walkthrough has the detail and the reasons.
On Azure DevOps, do steps 1 and 2 here, create the identities of step 3 with the roles its table
gives, and take their federated credentials from [Azure DevOps](#azure-devops), step 2, instead
of the table's subjects. Then skip to that section.

1. **Check the subscription** with the module's preflight script, from a clone of the module at
   the version `install/main.tf` pins. Pass `--principal` with the object id of the identity that
   will apply (step 3). Without it the role check is skipped.
   [Preflight](https://masterlydata.com/docs/self-hosted/install/#before-the-first-apply).
   Also register `GitHub.Network` if you will use GitHub-hosted runners with private networking.
2. **Create the state storage account.** Use one container for every root in this repository:
   each root has its own key (`<install>-network.tfstate`, `<install>-install.tfstate`). Treat it as
   a secrets store, because it is one: state holds the install's secrets in plaintext.
   [State backend](https://masterlydata.com/docs/self-hosted/install/#before-the-first-apply).
3. **Create two identities per Install** (Entra app registrations or user-assigned managed
   identities). Give each one a federated credential for this repository:

   | GitHub Environment | Federated credential subject | Azure roles |
   |---|---|---|
   | `prod-plan` | `repo:<owner>/<repo>:environment:prod-plan` | Reader on the subscription; Storage Blob Data Reader on the state container (pull-request plans take no state lock); after the first apply, Key Vault Secrets User on the install's vault |
   | `prod-apply` | `repo:<owner>/<repo>:environment:prod-apply` | Contributor and User Access Administrator on the subscription; Storage Blob Data Contributor on the state container |

   **Not yet confirmed against Azure:** once the install exists, a plan refreshes resources whose
   secrets Azure returns only through a `list*` action (Container Apps' `listSecrets`, for
   example), and Reader holds no such action. If a pull-request plan fails with
   `AuthorizationFailed` on a `.../list.../action`, grant exactly that action to the plan identity
   through a custom role, never Contributor. Masterly's end-to-end test of this template
   establishes the full set, and this table will name it.

   The apply identity needs `Microsoft.Authorization/roleDefinitions/write`, because the module
   defines its own narrow roles on the install's Key Vault. Role Based Access Control
   Administrator assigns roles but cannot define them; User Access Administrator, Owner or a
   custom role carrying that action can. The preflight of step 1 checks it.

   They are separate so that the identity a pull request runs as cannot change your Azure
   resources or rewrite state. That split does not stop a pull request from **reading** what the
   plan can read; the next section says exactly what that is.

### What a pull request can reach

A pull request can change the Terraform a plan runs, and Terraform can run code during a plan
(an `external` data source, a provider of its own). So treat a plan as running whatever the pull
request's author wrote, with the `<install>-plan` Environment's access:

- **Every bundle secret** on that Environment: the licence, the registry password, the OIDC
  client secret, and the database URL if you bring your own database. A plan needs them.
- **The state**, read-only. State holds the install's secrets in plaintext, including ones
  Terraform generated.
- **The install's Key Vault secrets**, read-only.
- **Your subscription**, read-only.

It cannot apply, change Azure resources, write state, or reach the `<install>-apply` identity,
**provided the runner leaves nothing behind for the next job**. Use an ephemeral runner, one
that runs one job and is destroyed: GitHub-hosted runners with private networking are, and so
is a self-hosted runner registered with `--ephemeral` or as a Container Apps job. A persistent
self-hosted runner that runs both plans and applies would let a pull request plant something an
apply then runs with the deploying identity, so the template supports ephemeral runners only.

So **limit who can open pull requests here to the people you would trust with those secrets**.
For a stricter line, add required reviewers to `<install>-plan` too: then no pull request's plan
runs until someone has read the change.

## 2. GitHub setup

In this repository's settings:

- **Environments.** Create `prod-plan` with no reviewers. Create `prod-apply` with **required
  reviewers** and a deployment-branch rule allowing `main` only.
- **Branch protection on `main`.** Require pull requests and the `validate` and `plan` checks.
  If your GitHub plan cannot enforce this on a private repository, the apply job's guard still
  refuses a commit that no pull request carried. That guard is a backstop, not a substitute.
- **Variables**, on both Environments:

  | Variable | Value |
  |---|---|
  | `AZURE_CLIENT_ID` | The identity for that Environment (table above) |
  | `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | Your tenant and the install's subscription |
  | `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT` | The state account from step 2 |
  | `REGISTRY_USERNAME` | The registry pull token's name, from your install bundle |
  | `LICENSE_PUBLIC_JWK` | The contents of `license-issuer.jwk.json` from your install bundle. It is public, and kept out of the repository anyway |

- **Secrets**, on both Environments, from your install bundle and your identity provider:
  `TF_VAR_REGISTRY_PASSWORD`, `TF_VAR_LICENSE_TOKEN`, `TF_VAR_OIDC_CLIENT_SECRET`,
  `TF_VAR_BUILTIN_AUTH_CLIENT_SECRET`, and optionally `TF_VAR_BREAKGLASS_SECRET_HASH` and
  `TF_VAR_EXTERNAL_DATABASE_URL`. Never commit them, and never
  commit the bundle.
- **Repository variable `MASTERLY_RUNNER`**: the runner label for `install/` (next section). With
  several Installs in different networks, set `MASTERLY_RUNNER_<INSTALL>` per Install instead
  (`MASTERLY_RUNNER_PROD`). Plan and apply stop with an error naming the variable if it is missing.

## 3. The runner

`install/` must be planned and applied from inside the install's network, in the `snet-runner`
subnet that `network/` creates. There are two ways to put a runner there.

- **GitHub-hosted runners with Azure private networking** (GitHub Team or Enterprise Cloud).
  GitHub runs the runner in your subnet, and there is nothing for you to operate. Set
  `github_business_id` in `network/terraform.tfvars`, and apply `network/`. Then use its
  `network_settings_id` output to create a hosted compute network configuration and a runner group
  in GitHub, add a larger runner to the group, and set `MASTERLY_RUNNER` to its name. See
  [GitHub's guide](https://docs.github.com/en/organizations/managing-organization-settings/configuring-private-networking-for-github-hosted-runners-in-your-organization).
- **A self-hosted runner** in `snet-runner`: a Container Apps job using the GitHub runner scaler,
  or a VM. Make it **ephemeral** (one job, then gone: `--ephemeral` when you register it), for the
  reason in "What a pull request can reach". Give it a label and set `MASTERLY_RUNNER` to that
  label. It needs `bash`, `python3`, `unzip` and `git`. Register it to this repository only.

**The workflows check this before every `install/` plan and apply.** If none of the runner's
addresses is inside the install's network, the job stops at once and says so. Without the check,
a first apply from outside would get as far as creating Postgres, Redis and Service Bus, which bill
from then on, and then fail at the vault with `403 ForbiddenByConnection`. The allowed network is
`address_space` in `network/terraform.tfvars`. If your runner is in a peered network, or you
deleted `network/`, set the Actions variable `MASTERLY_RUNNER_NETWORKS` (or
`MASTERLY_RUNNER_NETWORKS_<INSTALL>`) to its CIDRs, comma-separated. The check proves the address
range, not private DNS: a runner in the VNet whose DNS does not resolve the vault's private
endpoint still fails at the vault.

The remaining alternative is `key_vault_deployer_ip_rules` with a fixed public egress address
instead of `key_vault_deployer_in_vnet`. The README of the module explains it. The template does
not offer it as a setting yet: choosing it means editing `install/main.tf` and removing the
network check from `.github/workflows/terraform.yml`, because a runner allowed in by address is
outside the network by design.

## 4. The first install

1. **Pull request 1: the network.** Fill `deployments/prod/network/terraform.tfvars` and merge.
   `apply` applies `network/` after your approval. A change under `network/` plans and applies
   `network/` only. Set up the runner (section 3) now.
2. **Pull request 2: the install.** Fill `deployments/prod/install/terraform.tfvars`, review the
   plan comment, and merge. This is **apply 1**.
3. **Register sign-in.** Read the `frontend_url` output of the apply. Register
   `https://<host>/api/auth/callback` at your identity provider for the application's sign-in,
   and `https://<host>/.auth/login/aad/callback` as a Web redirect URI, with ID tokens enabled,
   on `builtin_auth_client_id`'s registration for the platform sign-in gate. Until the second is
   registered, the gate refuses every browser. Then set `oidc_redirect_uri` in
   `install/terraform.tfvars`.
4. **Pull request 3: apply 2.** Merge that one-line change. Then sign in as `initial_owner_email`:
   once at the platform gate, then in the application.

Then continue with
[first sign-in and configuration](https://masterlydata.com/docs/self-hosted/deploy/#step-7--first-sign-in-and-the-license).

## Azure DevOps

The same repository runs on Azure Pipelines, for an organization whose Git is Azure Repos
(Azure DevOps Services; Azure DevOps Server is not covered). Nothing about the Terraform changes.
What GitHub calls one thing, Azure DevOps splits:

| On GitHub | On Azure DevOps |
|---|---|
| `<install>-plan` Environment: the plan identity's federated credential, and the bundle secrets | Service connection `masterly-<install>-plan` (workload identity federation) and variable group `masterly-<install>-plan` |
| `<install>-apply` Environment: required reviewers, `main` only, the apply identity, the secrets | Environment `<install>-apply` (approval, branch control, exclusive lock), service connection `masterly-<install>-apply` (approval, branch control) and variable group `masterly-<install>-apply` (branch control) |
| `MASTERLY_RUNNER`: a runner inside the install's network | An agent pool inside the install's network, named in `.azure-pipelines/installs.yml` |
| Branch protection on `main` | Branch policies on `main`: a required group of reviewers, `validate` and `plan` as build validation |
| Dependabot | `.azure-pipelines/module-upgrade.yml`, signed in as its own identity |

Do section 1 first (preflight, state account, two identities per Install with section 1's
roles). Then, in the Azure DevOps project that holds the repository:

### 1. Bring the repository into Azure Repos

**Repos → Import repository**, from `https://github.com/masterly-data/masterly-install-reference.git`.
`.github/` does nothing in Azure DevOps: keep it or delete it. Everything below names the Install
`prod`; repeat the per-Install steps for each Install you add.

### 2. Two service connections per Install, with no secret

For each of the two identities from section 1, in **Project settings → Service connections → New
service connection → Azure Resource Manager**:

1. **Identity type:** *App registration or managed identity (manual)*. **Credential:** *Workload
   identity federation*. Do not use the automatic option: it creates its own identity and makes it
   Contributor, which the plan identity must never be.
2. **Name** it exactly `masterly-prod-plan` or `masterly-prod-apply`. The pipelines refer to it by
   that name.
3. Azure DevOps shows an **Issuer** and a **Subject identifier**. Add a federated credential with
   those two values, and the audience `api://AzureADTokenExchange`, to the matching identity.
   Copy the values; do not construct them:

   ```bash
   # A user-assigned managed identity
   az identity federated-credential create --name azure-devops-masterly-prod-plan \
     --identity-name <identity> --resource-group <rg> \
     --issuer "<Issuer>" --subject "<Subject identifier>" --audiences api://AzureADTokenExchange
   # Or an app registration
   az ad app federated-credential create --id <application id> --parameters \
     '{"name":"azure-devops-masterly-prod-plan","issuer":"<Issuer>","subject":"<Subject identifier>","audiences":["api://AzureADTokenExchange"]}'
   ```

4. Finish with **Scope level** *Subscription*, the install's subscription, the identity's client
   id and your tenant id, then **Verify and save**. Leave **Grant access permission to all
   pipelines** cleared.

If verification fails with `AADSTS700238`, your tenant restricts workload identity federation:
ask your Entra administrators to allow it for your Azure DevOps organization.

### 3. Two variable groups per Install

In **Pipelines → Library**, create `masterly-prod-plan` and `masterly-prod-apply`, with the same
variables in both. Leave **Allow access to all pipelines** cleared.

| Variable | Secret | Value |
|---|---|---|
| `AZURE_SUBSCRIPTION_ID` | no | The install's subscription |
| `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT` | no | The state account from section 1 |
| `REGISTRY_USERNAME` | no | The registry pull token's name, from your install bundle |
| `LICENSE_PUBLIC_JWK` | no | The contents of `license-issuer.jwk.json` from your install bundle. It is public, and kept out of the repository anyway |
| `TF_VAR_REGISTRY_PASSWORD`, `TF_VAR_LICENSE_TOKEN`, `TF_VAR_OIDC_CLIENT_SECRET`, `TF_VAR_BUILTIN_AUTH_CLIENT_SECRET` | **yes** | From your install bundle and your identity provider |
| `TF_VAR_BREAKGLASS_SECRET_HASH`, `TF_VAR_EXTERNAL_DATABASE_URL` | **yes** | Optional. Leave them out to keep break-glass off and use the module's own database |
| `MASTERLY_RUNNER_NETWORKS` | no | Optional: the agent's CIDRs, comma-separated, when it is not in `network/`'s `address_space` (step 4) |

Mark the secret ones with the lock. A pipeline stops, naming the variable and the group, when a
required one is missing. A group linked to an Azure Key Vault cannot hold these names, because
Key Vault secret names allow no underscore: keep them as secret variables of the group.

### 4. An agent pool inside the install's network

`install/` must be planned and applied from inside the install's network, in the `snet-runner`
subnet that `network/` creates, for the reason in section 3. The agents must be **stateless**: each
takes one job and is discarded. A plan runs whatever Terraform a pull request contains, and an
agent that also runs applies could keep something that pull request left behind. Two ways:

- **Managed DevOps Pools** (recommended). Microsoft runs the agents in your subnet, fresh for
  every job, with nothing for you to operate.
  1. Set `runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"` in
     `network/terraform.tfvars` before you apply `network/` (step 9).
  2. Register the `Microsoft.DevOpsInfrastructure` and `Microsoft.DevCenter` resource providers,
     and give the `DevOpsInfrastructure` service principal **Reader** and **Network Contributor**
     on the install's VNet:

     ```bash
     sp=$(az ad sp list --display-name DevOpsInfrastructure --query "[0].id" -o tsv)
     vnet=$(az network vnet show -g rg-masterly-prod-network -n vnet-masterly-prod --query id -o tsv)
     az role assignment create --assignee-object-id "$sp" --assignee-principal-type ServicePrincipal --role Reader --scope "$vnet"
     az role assignment create --assignee-object-id "$sp" --assignee-principal-type ServicePrincipal --role "Network Contributor" --scope "$vnet"
     ```

  3. Create a Dev Center and a Dev Center project, then the pool, in the install's region: agent
     state **Fresh agent every time**, an Azure Pipelines Ubuntu image (it has the Azure CLI,
     Python and Git), networking **Agents injected into existing virtual network** on
     `snet-runner`, and access for this Azure DevOps organization and project only. Name it
     `masterly-prod`. See
     [Managed DevOps Pools networking](https://learn.microsoft.com/azure/devops/managed-devops-pools/configure-networking).
     Managed DevOps Pools reserve `172.17.0.0/16`: keep it out of `address_space` and of
     anything the agents must reach.
- **A self-hosted agent that takes one job and exits**: a Container Apps job using the Azure
  Pipelines scaler, running the agent with `--once`, in a *workload profiles* Container Apps
  environment on `snet-runner` (set `runner_subnet_delegation = "Microsoft.App/environments"`; a
  workload profiles environment needs a `/27` or larger, and `snet-runner` is a `/24`, too small
  for a Consumption-only environment, which needs a `/23`), or Virtual Machine Scale Set agents
  with **Automatically tear down virtual machines after every use**. The agent needs Linux (amd64
  or arm64), `bash`, `python3`, `git`, `curl`, `unzip`, `sha256sum` and the Azure CLI. Never a
  persistent agent.

Whichever you choose:

- **Permit the pipelines.** As soon as the pool exists, open its **Security → Pipeline
  permissions** and permit `masterly-plan` and `masterly-apply` (step 6). Otherwise the first run
  that needs it waits until someone permits it.
- **Egress.** Through your firewall, the agent needs what
  [Azure Pipelines agents need](https://learn.microsoft.com/azure/devops/organizations/security/allow-list-ip-url),
  plus `login.microsoftonline.com` and `management.azure.com` for Azure; for Terraform,
  `registry.terraform.io`, `releases.hashicorp.com`, `github.com` (the module, fetched with git)
  and `release-assets.githubusercontent.com` (where GitHub redirects the `azapi` provider's
  download); and the state account.
- **DNS.** The agent must resolve the install's private endpoints (the Key Vault's above all) to
  their private addresses. With your own DNS servers, forward the `privatelink` zones to Azure.
- **The network check.** Before every `install/` plan and apply, the pipeline stops if none of
  the agent's addresses is inside `network/`'s `address_space`. For an agent in a peered network,
  or when you deleted `network/`, set `MASTERLY_RUNNER_NETWORKS` (or
  `MASTERLY_RUNNER_NETWORKS_PROD`) in both variable groups. The check proves the address range,
  not DNS.

`network/` runs on Microsoft-hosted `ubuntu-latest` agents: it touches no vault, and on the first
pull request the install's network does not exist yet. If your organization allows no
Microsoft-hosted agents, give the Install a `networkPool` (step 5) outside that network, and
change the `vmImage: ubuntu-latest` lines of `installs.yml` (the job that selects the Installs),
`validate.yml` and `module-upgrade.yml` to a pool of yours. None of those needs Azure access.

### 5. List the Installs

`.azure-pipelines/installs.yml` names each Install and its agent pool, between the
`# installs: begin` and `# installs: end` lines:

```yaml
      - name: prod
        pool: masterly-prod
```

Azure Pipelines resolves pools, service connections, variable groups and Environments before a
run starts, so the pipelines cannot find the Installs at run time as the GitHub workflows do.
`validate`, `plan` and `apply` fail when this list and the directories under `deployments/`
disagree.

**Add the `pool` line only once the pool exists.** Azure Pipelines refuses to queue a run that
names a pool that does not exist, and the pool needs the network that your first pull request
creates. The template ships with the line commented out. Until it is there, the Install's
`install/` is neither planned nor applied, and a pull request that changes `install/` fails with
the line to add.

### 6. Create the pipelines

In **Pipelines → New pipeline → Azure Repos Git →** this repository **→ Existing Azure Pipelines
YAML file**, create four pipelines and save each without running it:

| Pipeline | File | Runs |
|---|---|---|
| `masterly-validate` | `.azure-pipelines/validate.yml` | Every pull request (step 8), every push to `main`, daily |
| `masterly-plan` | `.azure-pipelines/plan.yml` | Every pull request (step 8) |
| `masterly-apply` | `.azure-pipelines/apply.yml` | Every merge to `main` that touches `deployments/`, `.azure-pipelines/` or `scripts/` |
| `masterly-module-upgrade` | `.azure-pipelines/module-upgrade.yml` | Daily |

**The identity that proposes upgrades.** `masterly-module-upgrade` pushes branches and opens pull
requests as an identity of its own, never as the project's build service:

1. Create a user-assigned managed identity (or app registration) with no Azure role, and add it
   to the Azure DevOps organization (**Organization settings → Users → Add users**, access level
   *Basic*) and to this project's *Readers* group.
2. On this repository (**Project settings → Repositories →** this repository **→ Security**), give
   it **Contribute**, **Create branch** and **Contribute to pull requests**.
3. Create a service connection of type **Azure DevOps** named `masterly-module-upgrade`, with that
   identity. It uses workload identity federation: add the federated credential it shows, as in
   step 2.

Then give each protected resource to the pipeline that needs it and no other, in the resource's
**Security → Pipeline permissions**:

| Resource | `masterly-plan` | `masterly-apply` | `masterly-module-upgrade` |
|---|---|---|---|
| Service connection and variable group `masterly-prod-plan` | yes | no | no |
| Service connection and variable group `masterly-prod-apply` | no | yes | no |
| Environment `prod-apply` | no | yes | no |
| Agent pool `masterly-prod` | yes | yes | no |
| Service connection `masterly-module-upgrade` | no | no | yes |

Add a **Branch control** check (`refs/heads/main`) to `masterly-module-upgrade` as well.

**Leave the project's build service** (*<project> Build Service (<organization>)*) **with its
default permissions on this repository**: read only. Every pull request's plan run carries the
build service's token, so whatever the build service may do, any pull request may do. With
**Contribute to pull requests**, the pipeline would also comment each plan on its pull request
(otherwise the plan is on the run's summary, one click from the pull request), but that
permission includes voting unless *Strict Vote Mode* is on, so a pull request's plan could approve
pull requests. Grant it only with *Strict Vote Mode* on and the required reviewer group of step 8,
and never grant it **Contribute** or **Create branch**.

In the pipeline security of `masterly-apply`, keep **Queue builds** to the people who may start an
apply.

### 7. The Environment and its checks

In **Pipelines → Environments**, create `prod-apply` with no resource, **before the first apply
runs**: Azure DevOps creates a missing Environment on first use, with no checks at all. In its
**Approvals and checks**, add:

- **Approvals**, naming who approves an apply. Clear *Allow approvers to approve their own runs*
  if the person who completes a pull request should not also approve its apply.
- **Branch control**: allowed branches `refs/heads/main`, with *Verify branch protection*.
- **Exclusive lock**, so applies of one Install run one at a time, in order.

On the service connection `masterly-prod-apply`, add **Branch control** (the same) **and
Approvals** (the same approvers), and on the variable group `masterly-prod-apply`, **Branch
control**. **These are required.** A pipeline run takes its YAML from the commit it runs, so a
branch can change what the pipeline does, and the Environment's checks hold only for YAML that
names the Environment. The checks on the service connection hold for any run that uses the apply
identity, whatever its YAML: branch control keeps every branch but `main` away from it, and the
approval means no run uses it without a person agreeing, even one queued by hand or through the
REST API. An apply therefore asks for two approvals, the Environment's and the service
connection's, both in the run's checks panel. If one is enough for you, keep the service
connection's and drop the Environment's.

For a stricter line, add an **Approvals** check to the service connection `masterly-prod-plan`
too: then no pull request's plan runs until someone has read the change.

### 8. Branch policies on main

In **Repos → Branches → `main` → Branch policies**:

- **Automatically included reviewers**: a group of the people who may approve infrastructure
  changes, **required**. A required group's approval cannot come from a pipeline identity.
- **Require a minimum number of reviewers**: at least one, with *Prohibit the most recent pusher
  from approving their own changes* and, under *When new changes are pushed*, *Reset all approval
  votes*.
- **Limit merge types** to *Merge (no fast-forward)* and *Squash merge*. The apply refuses a commit
  that a completed pull request did not create, and *Rebase and fast-forward* creates none.
- **Build validation**: `masterly-validate` and `masterly-plan`, both required and automatic.
- Keep **Bypass policies** permissions to as few people as possible.

In **Project settings → Repositories →** this repository **→ Settings**:

- **Forks**: *Off*, so nobody who can only read this repository can open a pull request whose plan
  runs (see "What a pull request can reach" below). Turning it off removes no existing fork.
- **Strict Vote Mode**: *On*, so voting on a pull request needs **Contribute**. A pipeline
  identity given **Contribute to pull requests** for plan comments (step 6) can then comment but
  not vote. Your required reviewer group needs **Contribute** on this repository too, or its
  approvals do not count and no pull request can be completed.

In **Project settings → Pipelines → Settings**, keep *Limit job authorization scope to current
project*, *Protect access to repositories in YAML pipelines*, *Disable implied YAML CI trigger*
and *Limit variables that can be set at queue time* on.

### 9. The first install

The order of section 4:

1. **Pull request 1: the network.** Fill `network/terraform.tfvars` (with
   `runner_subnet_delegation` for Managed DevOps Pools) and leave `pool` commented out in
   `installs.yml`. Only `network/` is planned; approve its apply.
2. **The agent pool** (step 4), now that its subnet exists, with its pipeline permissions.
3. **Pull request 2: the install.** Uncomment `pool: masterly-prod` in `installs.yml` and fill
   `install/terraform.tfvars`. This is apply 1.
4. **Register sign-in**, then **pull request 3**, the one-line `oidc_redirect_uri` change: apply 2.

### What a pull request can reach, on Azure DevOps

A pull request's plan runs whatever Terraform the pull request contains, as `masterly-prod-plan`,
with the variable group `masterly-prod-plan`, on an agent inside the install's network. So its
author can **read** every bundle secret, the state and the install's vault secrets, as on GitHub.

So limit who can put code into a pull request here to the people you would trust with those
secrets. On Azure Repos that is more than **Contribute**: whoever has **Create branch** can push
a new branch (its creator gets Contribute on it) and open a pull request from it, and both are
granted to the project's *Contributors* group by default. Set **Contribute** and **Create branch**
on this repository for that group, or for a group of your own, to those people only.

Forks need a setting of their own. Anyone who can read this repository can fork it into any
project where they may create repositories, and open a pull request from the fork, which is
planned like any other. So turn **Forks** off for this repository (step 8), and check that no
fork exists already: turning it off removes none.

The plan run also carries the project build service's token, which can do on this repository
only what step 6 leaves it: read.

It cannot reach the apply identity. The plan pipeline is not permitted to use
`masterly-prod-apply` (step 6); a run from any branch but `main` fails that service connection's
branch control, and no run uses it without an approval (step 7). That holds only while the agents
stay stateless (step 4) and the build service cannot push or vote (step 6).

### Where the pipelines differ from the GitHub workflows

- **Terraform 1.12.2**, not 1.10.5: 1.12.0 is the first release whose state backend signs in
  through an Azure DevOps service connection. Both are inside the roots' `required_version`. The
  version and the archive's checksums are in `.azure-pipelines/templates/terraform-install.yml`.
- **Approval per Install per run, on the identity.** `network/` and `install/` of one Install run
  in one stage, so one round of approval covers both when a change touches both. The approval sits
  on the apply service connection as well as the Environment (step 7).
- **The plan is on the run's summary**, and on the pull request only if you opt in (step 6).
- **The apply guard also runs on manual runs**, and asks Azure Repos which completed pull request
  created the commit, hence the merge types in step 8.
- **Module upgrades arrive one pull request per Install**, so non-production can go first. To
  decline a version, abandon its pull request: the version is not proposed again. An older
  upgrade pull request is not closed when a newer version arrives; abandon it yourself. If you
  already run Renovate, its `terraform` manager with a seven-day `minimumReleaseAge` does the same
  job; then disable `masterly-module-upgrade`.

### Status of the Azure DevOps pipelines

The end-to-end run, once it runs, will apply a production install through the GitHub workflows
only. The Azure DevOps pipelines have **not yet run end to end in an Azure DevOps organization
against Azure**. They were checked when they were written: against Azure Pipelines' YAML schema, with
shellcheck, by the scripts' selftests, and with `terraform validate` and `test`. This template's
own CI runs on GitHub and does not yet run those checks, so a later change to the Azure pipelines
is not checked by it. In a repository on Azure DevOps, `masterly-validate` runs the selftests and
the Install list check on every pull request. Plan your first install with Masterly alongside,
and expect this section to change as that run teaches us.

## Upgrades

Dependabot opens a pull request when a new module version is published (on Azure DevOps,
`masterly-module-upgrade` does, one per Install). Before you merge one:

1. **Read the module's [CHANGELOG](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/CHANGELOG.md)**
   for every version in between. It says what an upgrade needs from you.
2. **Make any change the CHANGELOG asks for** in the same pull request. From module 0.23.0 the
   module chooses the images itself, so a version bump changes no image line. If your
   `terraform.tfvars` names images anyway, `python3 scripts/check_template_pin.py --write` sets
   them to the new version's pair, and `validate` fails until they match.
3. **Upgrade non-production first** when you have more than one Install.

**An Install created from this template before module 0.26.0** runs every app in one Container
Apps environment on `snet-aca`. Today's `install/main.tf` places them in the front, app and
workers environments from the first apply, which an existing Install must not take in one step.
Apply `network/` first, for the three new subnets. Then move in the four applies the module's
[networking guide](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/networking.md#retiring-the-runtime-environment)
gives: the subnet ids, then `workers_environment`, then the frontend, edge and api together, then
`retire_runtime_environment`. Each move replaces the apps it names, with downtime, and the third
changes `frontend_url`, so register the new callback at your identity provider first. Keep
`aca_subnet_id` and `snet-aca` until the last of those applies has run, and take the
`migrations` step below too.

**An Install created from this template before module 0.27.0** migrates at start, and 0.27.0
refuses a production plan that does not say where migrations run. In the pull request that moves
it to 0.27.0:

- Set `migrations = "start"` where today's `install/main.tf` sets `"job"`, and leave out
  `migrate_job_environment`. Nothing about the database changes. Every plan then warns that
  `"start"` departs from the module's baseline, until you move.
- Set the platform sign-in gate, which 0.27.0 requires in production: `builtin_auth` and
  `builtin_auth_client_secret` as today's `install/main.tf` has them, with the new variable, the
  new secret and the second callback of [The first install](#4-the-first-install), step 3. Its
  first apply gates `ca-frontend`, so register the callback before you merge. Or record why the
  Install runs without it, with `builtin_auth_opt_out = { reason = "..." }`; every plan then
  warns, quoting the reason.
- Remove `aca_subnet_id` and its `data "azurerm_subnet" "aca"` block from `install/main.tf`, once
  the Install is retired. Nothing runs on `snet-aca`, so the plan should show no change from it;
  if it shows the private DNS zone links replaced, keep `aca_subnet_id` (the module's CHANGELOG,
  0.27.0, says why).

Apply it in a maintenance window. 0.27.0 replaces the apps' Key Vault Crypto Officer grants with
narrower roles, and until Azure propagates them, which can take minutes, the audit signing-key
route, the audit export and online verify can fail and succeed on retry. The apply identity
needs `Microsoft.Authorization/roleDefinitions/write` for those roles (section 1, step 3).

Then, each in a pull request of its own: delete `snet-aca` and the `aca_subnet_id` output from
`network/`, which the template no longer has; and move to `migrations = "job"` with
`migrate_job_environment = "workers"` in the order the module's
[data-plane guide](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/docs/data-plane.md#the-migrate-job)
gives, so that no app's identity stays a database administrator.

Terraform seeds the container images and then stops managing them. Rolling the running apps to a
new image is a separate step:
[Upgrades](https://masterlydata.com/docs/self-hosted/install/#upgrades).

## Another Install

Copy `deployments/prod/` to `deployments/nonprod/`, change `install` in both `terraform.tfvars`
files, and give the new network a different `address_space`. Create `nonprod-plan` and
`nonprod-apply` Environments with their own identities. Each Install has its own state, its own
module version and its own approvals.

On Azure DevOps the new Install arrives in the order of its first install, because its agent pool
needs its network, and a run that names anything that does not exist yet is not queued:

1. **First**, create its identities, its two service connections and two variable groups, and
   its `nonprod-apply` Environment with their checks ([Azure DevOps](#azure-devops), steps 2, 3,
   6 and 7).
2. **Pull request 1** adds `deployments/nonprod/network/` only, and `- name: nonprod` to
   `.azure-pipelines/installs.yml` with no `pool`. Only nonprod's network is new. Because the
   pull request changes `installs.yml`, the pipelines treat it as touching every Install: prod is
   planned again, and its apply, which changes nothing, asks for approval like any other.
3. **Its agent pool** (step 4), in the new network's `snet-runner`, with its pipeline permissions.
4. **Pull request 2** adds `deployments/nonprod/install/` and `pool: <its pool>` under
   `- name: nonprod`.

A pull request that adds `deployments/nonprod/install/` before the Install has a pool fails, and
says which line to add.

## Checks you can run locally

No cloud access and no secrets:

```bash
terraform fmt -check -recursive
for r in deployments/*/network deployments/*/install; do terraform -chdir=$r init -backend=false && terraform -chdir=$r validate; done
terraform -chdir=deployments/prod/install test
terraform -chdir=deployments/prod/network test
python3 scripts/check_template_pin.py --selftest && python3 scripts/check_template_pin.py
python3 scripts/changed_installs.py --selftest
python3 scripts/check_runner_network.py --selftest
for s in ado_installs ado_apply_guard ado_plan_comment ado_module_upgrade; do python3 scripts/$s.py --selftest; done
python3 scripts/ado_installs.py check
```

## What this repository does not hold

- **Your Masterly configuration** (data models, rules, sources). That belongs in a separate
  configuration repository when an Environment runs in GitOps mode. Keeping the two apart keeps
  the identity that can change Azure resources away from the token that edits configuration.
- **Secrets, the install bundle, or any master data.**

## Support and security

- Questions about Masterly: the contacts in your install bundle.
- A security issue in this repository: see [SECURITY.md](SECURITY.md). In the module: its
  [SECURITY.md](https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/SECURITY.md).
  Never open a public issue for one.

Licensed under Apache-2.0 (`LICENSE`, `NOTICE`).
