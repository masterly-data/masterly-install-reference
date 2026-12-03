# Agent guidance for this repository

This repository runs a self-hosted Masterly install on Azure. It was created from
`masterly-data/masterly-install-reference`. `AGENTS.md` is a symlink to this file.

## What lives where

- `deployments/<install>/network/` and `deployments/<install>/install/` are two Terraform root
  configurations per Install, each with its own state. `network/` applies before `install/`.
- The Masterly module is consumed from the Terraform Registry at an exact version in
  `install/main.tf`. Never change it to a range, a branch or a local path, and never copy the
  module's code into this repository.
- GitHub workflows, in `.github/workflows/`: `validate.yml` (no secrets), `plan.yml` (pull
  requests), `apply.yml` (merge to `main`, behind the `<install>-apply` Environment), and
  `terraform.yml`, which the two call. `workflow-hardening.yml` runs zizmor over them with the
  policy in `.github/zizmor.yml`; both are verbatim copies of `masterly-framework/repo-templates/zizmor/`
  and are never edited here.
- Azure Pipelines, in `.azure-pipelines/`: the same `validate.yml`, `plan.yml` and `apply.yml`,
  plus `module-upgrade.yml` in place of Dependabot. `installs.yml` lists the Installs and their
  agent pools; `scripts/ado_installs.py check` fails when it and `deployments/` disagree. A
  repository uses one CI host; the other's directory is inert.

## Rules

- **Never commit a secret or the install bundle.** Secrets are GitHub Environment secrets, or
  secret variables of the `masterly-<install>-plan` and `-apply` variable groups on Azure DevOps,
  and reach Terraform as `TF_VAR_*`. `terraform.tfvars` holds non-secret values only.
- **Never type a version or an image tag.** A module upgrade changes the `version` line; from
  module 0.23.0 the module chooses the images, so the roots name none. Read the module's CHANGELOG
  for each version you cross.
- **A plan runs whatever a pull request wrote**, with the plan identity and its secrets. Keep
  runners and agents ephemeral, and never give the plan identity write access to state or to
  Azure. On Azure DevOps, never permit the plan pipeline to use a `masterly-<install>-apply`
  resource, never remove the branch control or approval check from one, and never give the
  project build service write access to this repository: every plan run carries its token.
- **On Azure DevOps, an Install names its `pool` in `installs.yml` only once the pool exists.**
  A run that names a missing pool is not queued at all.
- **Never apply from a laptop to an Install this repository's pipeline owns**, and never run
  `terraform destroy` here without the owner asking for it in so many words.
- **`install/` needs a runner inside the install's network.** A plan or apply failing at the Key
  Vault means the runner is outside it. The fix is the runner, not a firewall exception.

## Checks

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
