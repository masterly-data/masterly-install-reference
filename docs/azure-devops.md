# Azure DevOps

The same repository runs on Azure Pipelines when your Git is in Azure Repos. Azure DevOps Server is
not covered. The Terraform does not change. What GitHub keeps in one place, Azure DevOps splits:

| On GitHub | On Azure DevOps |
|---|---|
| `<install>-plan` Environment | Service connection and variable group `masterly-<install>-plan` |
| `<install>-apply` Environment | Environment `<install>-apply`, plus service connection and variable group `masterly-<install>-apply`, each with checks |
| `MASTERLY_RUNNER` | An agent pool inside the install's network, named in `.azure-pipelines/installs.yml` |
| Branch protection on `main` | Branch policies on `main` |
| Dependabot | `.azure-pipelines/module-upgrade.yml` |

First do [Before the first apply](../README.md#before-the-first-apply): preflight, the state
account, and two identities per Install with the roles given there. Read
[What a pull request can reach](../README.md#what-a-pull-request-can-reach) too. The steps below
name the Install `prod`; repeat the per-Install steps for each Install you add.

## 1. Bring the repository into Azure Repos

Go to **Repos → Import repository** and import
`https://github.com/masterly-data/masterly-install-reference.git`. The `.github/` directory does
nothing in Azure DevOps; keep it or delete it.

## 2. Two service connections per Install, with no secret

For each identity, go to **Project settings → Service connections → New → Azure Resource
Manager**:

1. Choose *App registration or managed identity (manual)* with *Workload identity federation*. The
   automatic option creates its own identity and makes it Contributor, which the plan identity must
   never be.
2. Name it exactly `masterly-prod-plan` or `masterly-prod-apply`.
3. Copy the **Issuer** and **Subject identifier** it shows. Add them as a federated credential on
   the matching identity, with the audience `api://AzureADTokenExchange`:

   ```bash
   az identity federated-credential create --name azure-devops-masterly-prod-plan \
     --identity-name <identity> --resource-group <rg> \
     --issuer "<Issuer>" --subject "<Subject identifier>" --audiences api://AzureADTokenExchange
   ```

   For an app registration, use `az ad app federated-credential create` instead.
4. Set the scope to the install's subscription, then choose **Verify and save**. Leave **Grant
   access permission to all pipelines** cleared.

If verification fails with `AADSTS700238`, your tenant restricts workload identity federation.
Your Entra administrators can allow it for your Azure DevOps organization.

## 3. Two variable groups per Install

In **Pipelines → Library**, create `masterly-prod-plan` and `masterly-prod-apply`. Both hold the
same variables. Leave **Allow access to all pipelines** cleared.

| Variable | Secret | Value |
|---|---|---|
| `AZURE_SUBSCRIPTION_ID` | no | The install's subscription |
| `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT` | no | The state account |
| `REGISTRY_USERNAME` | no | From the install bundle |
| `LICENSE_PUBLIC_JWK` | no | The contents of the bundle's `license-issuer.jwk.json` |
| `TF_VAR_REGISTRY_PASSWORD`, `TF_VAR_LICENSE_TOKEN`, `TF_VAR_OIDC_CLIENT_SECRET`, `TF_VAR_BUILTIN_AUTH_CLIENT_SECRET` | **yes** | From the install bundle and your identity provider |
| `TF_VAR_BREAKGLASS_SECRET_HASH`, `TF_VAR_EXTERNAL_DATABASE_URL` | **yes** | Optional |
| `MASTERLY_RUNNER_NETWORKS` | no | Optional: the agent's CIDRs, when the agent is outside `network/`'s `address_space` |

Keep the values in the variable groups themselves. A group linked to a Key Vault cannot hold these
names, because Key Vault secret names allow no underscore.

## 4. An agent pool inside the install's network

`install/` is planned and applied from the `snet-runner` subnet. The agents must be stateless:
each one takes one job and is then discarded. Use one of these:

- **Managed DevOps Pools** (recommended).
  1. Set `runner_subnet_delegation = "Microsoft.DevOpsInfrastructure/pools"` in
     `network/terraform.tfvars` before you apply `network/`.
  2. Register the `Microsoft.DevOpsInfrastructure` and `Microsoft.DevCenter` resource providers.
     Give the `DevOpsInfrastructure` service principal **Reader** and **Network Contributor** on
     the install's VNet.
  3. Create a Dev Center, a Dev Center project and the pool `masterly-prod`, with these settings:
     - *Fresh agent every time*;
     - an Azure Pipelines Ubuntu image;
     - agents injected into `snet-runner`;
     - access for this organization and project only.

     See [Managed DevOps Pools networking](https://learn.microsoft.com/azure/devops/managed-devops-pools/configure-networking).
     Keep `172.17.0.0/16` out of `address_space`: Managed DevOps Pools reserve it.
- **A self-hosted agent that runs one job and exits.** Either:
  - a Container Apps job with the Azure Pipelines scaler, running the agent with `--once`, with
    `runner_subnet_delegation = "Microsoft.App/environments"`; or
  - Virtual Machine Scale Set agents that tear down each VM after use.

  The agent needs Linux, `bash`, `python3`, `git`, `curl`, `unzip`, `sha256sum` and the Azure CLI.

Whichever you choose:

- **Pipeline permissions.** Permit `masterly-plan` and `masterly-apply` on the pool, under
  **Security → Pipeline permissions**.
- **Egress.** Allow what
  [Azure Pipelines agents need](https://learn.microsoft.com/azure/devops/organizations/security/allow-list-ip-url),
  plus these:
  - `login.microsoftonline.com` and `management.azure.com`;
  - `registry.terraform.io`, `releases.hashicorp.com`, `github.com` and
    `release-assets.githubusercontent.com`;
  - the state account.
- **DNS.** The agent must resolve the install's private endpoints, above all the Key Vault's.
- **Network check.** Before every `install/` plan and apply, the pipeline stops if the agent has no
  address inside `address_space`. For an agent in a peered network, set `MASTERLY_RUNNER_NETWORKS`
  in both variable groups, and `create_runner_subnet = false` in `network/terraform.tfvars`.

`network/` runs on Microsoft-hosted `ubuntu-latest` agents. If your organization allows none, give
the Install a `networkPool` in `installs.yml`, and change the `vmImage: ubuntu-latest` lines in
`installs.yml`, `validate.yml` and `module-upgrade.yml`.

## 5. List the Installs

`.azure-pipelines/installs.yml` names each Install and its agent pool:

```yaml
      - name: prod
        pool: masterly-prod
```

Azure Pipelines resolves its resources before a run starts, so the Installs are listed rather
than discovered. `validate`, `plan` and `apply` fail when this list and `deployments/` disagree.

Add the `pool` line only once the pool exists. Azure Pipelines does not queue a run that names a
missing pool. Until the line is there, `install/` is neither planned nor applied.

## 6. Create the pipelines

Go to **Pipelines → New pipeline → Azure Repos Git → this repository → Existing Azure Pipelines
YAML file**. Create these four pipelines, and save each one without running it:

| Pipeline | File |
|---|---|
| `masterly-validate` | `.azure-pipelines/validate.yml` |
| `masterly-plan` | `.azure-pipelines/plan.yml` |
| `masterly-apply` | `.azure-pipelines/apply.yml` |
| `masterly-module-upgrade` | `.azure-pipelines/module-upgrade.yml` |

`masterly-module-upgrade` proposes upgrades with an identity of its own:

1. Create an identity with no Azure role. Add it to the organization (access level *Basic*) and to
   this project's *Readers* group.
2. On this repository, give it **Contribute**, **Create branch** and **Contribute to pull
   requests**.
3. Create an **Azure DevOps** service connection named `masterly-module-upgrade` with that
   identity, using workload identity federation as in step 2.

Permit each resource for the pipeline that needs it and no other:

| Resource | `masterly-plan` | `masterly-apply` | `masterly-module-upgrade` |
|---|---|---|---|
| `masterly-prod-plan` (service connection and variable group) | yes | no | no |
| `masterly-prod-apply` (service connection and variable group) | no | yes | no |
| Environment `prod-apply` | no | yes | no |
| Agent pool `masterly-prod` | yes | yes | no |
| Service connection `masterly-module-upgrade` | no | no | yes |

Add a **Branch control** check (`refs/heads/main`) to `masterly-module-upgrade`.

Keep the project's build service read-only on this repository, because every plan run carries its
token. You may grant it **Contribute to pull requests**, so that plans are commented on the pull
request, but only with *Strict Vote Mode* on (step 8). Never grant it **Contribute** or **Create
branch**. Limit **Queue builds** on `masterly-apply` to the people who may start an apply.

## 7. The Environment and its checks

Create the Environment `prod-apply` in **Pipelines → Environments** before the first apply.
Otherwise Azure DevOps creates it on first use, with no checks. Give it these checks:

- **Approvals**;
- **Branch control**, allowing `refs/heads/main`, with *Verify branch protection*;
- **Exclusive lock**.

On the service connection `masterly-prod-apply`, add **Branch control** and **Approvals** too. On
the variable group `masterly-prod-apply`, add **Branch control**. These checks are required. A
run takes its YAML from its own commit, and only the checks on the identity hold whatever that
YAML says. An apply therefore asks for two approvals: the Environment's and the service
connection's.

For a stricter line, add **Approvals** to `masterly-prod-plan` as well.

## 8. Branch policies on main

In **Repos → Branches → `main` → Branch policies**:

- **Automatically included reviewers**: a group of infrastructure approvers, marked required.
- **Minimum number of reviewers**: at least one. Turn on *Prohibit the most recent pusher from
  approving*, and *Reset all approval votes* when new changes are pushed.
- **Limit merge types** to *Merge (no fast-forward)* and *Squash merge*. The apply refuses a commit
  that no completed pull request created.
- **Build validation**: `masterly-validate` and `masterly-plan`, both required.
- Give **Bypass policies** to as few people as possible.

In the repository's own settings:

- **Forks**: *Off*. Turning it off does not remove existing forks, so check for any.
- **Strict Vote Mode**: *On*. Your reviewer group then needs **Contribute** on the repository.

In **Project settings → Pipelines → Settings**, keep these on:

- *Limit job authorization scope to current project*;
- *Protect access to repositories in YAML pipelines*;
- *Disable implied YAML CI trigger*;
- *Limit variables that can be set at queue time*.

## 9. The first install

1. **Pull request 1: the network.** Set `runner_subnet_delegation` for Managed DevOps Pools, and
   leave `pool` commented out in `installs.yml`. Approve the apply.
2. **Create the agent pool** (step 4), with its pipeline permissions.
3. **Pull request 2: the install.** Uncomment `pool: masterly-prod` and fill in
   `install/terraform.tfvars`.
4. **Register sign-in, then pull request 3.** Follow
   [The first install](../README.md#the-first-install) on GitHub, steps 3 and 4.

## What a pull request can reach

The same as on GitHub, with three differences specific to Azure Repos:

- **Create branch.** Whoever has **Create branch** can open a pull request, and both it and
  **Contribute** go to the *Contributors* group by default. Limit both permissions to trusted
  people.
- **Forks.** Turn them off (step 8).
- **The build service.** The plan run carries its token, which can only read (step 6).

A pull request cannot reach the apply identity. Its service connection is not permitted for
`masterly-plan`, and its branch control and approval stop any other run. That holds while the
agents stay stateless and the build service cannot push or vote.

## Where the pipelines differ from the GitHub workflows

- **Terraform version.** The pipelines use Terraform 1.12.2, the first release whose state backend
  signs in through a service connection. The checksums are in
  `templates/terraform-install.yml`.
- **Approvals.** One Install's `network/` and `install/` share one stage, so one round of approval
  covers both.
- **The plan** is on the run's summary, and on the pull request only if you opt in (step 6).
- **The apply guard** also runs on manual runs.
- **Module upgrades** arrive one pull request per Install. To decline a version, abandon its pull
  request. Renovate's `terraform` manager with a seven-day `minimumReleaseAge` can replace
  `masterly-module-upgrade`.

## Another Install

A new Install arrives in this order, because its agent pool needs its network:

1. Create its identities, service connections, variable groups and `nonprod-apply` Environment,
   with their checks (steps 2, 3, 6 and 7).
2. In pull request 1, add `deployments/nonprod/network/`, and `- name: nonprod` with no `pool` in
   `installs.yml`.
3. Create its agent pool in the new network's `snet-runner` (step 4).
4. In pull request 2, add `deployments/nonprod/install/` and its `pool:` line.

## Status

These pipelines have not yet run end to end against Azure. When they were written, they were
checked against the Azure Pipelines YAML schema, with shellcheck, by the scripts' selftests, and
with `terraform validate` and `terraform test`. Plan your first install with Masterly alongside.
