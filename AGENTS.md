# Agent guidance

This repository runs a self-hosted Masterly install on Azure. It was created from
[`masterly-data/masterly-install-reference`](https://github.com/masterly-data/masterly-install-reference).
`CLAUDE.md` imports this file.

Start with `README.md`. Its "What you need" section lists every decision and value an install
takes, and the sections after it give the setup in order. On Azure DevOps, also read
`docs/azure-devops.md`.

## What lives where

- `deployments/<install>/network/` and `deployments/<install>/install/` are two Terraform roots
  per Install, each with its own state. `network/` is applied before `install/`.
- `install/main.tf` pins the Masterly module at an exact Terraform Registry version.
- `.github/workflows/` is for GitHub Actions and `.azure-pipelines/` is for Azure Pipelines. A
  repository uses one of them; the other does nothing. Masterly ships
  `.github/workflows/workflow-hardening.yml` and `.github/zizmor.yml`, so don't edit them here.
- `scripts/` holds helpers the workflows and pipelines call. Each one has `--selftest`.

## Rules

- Never commit a secret or the install bundle. Secrets are CI secrets and reach Terraform as
  `TF_VAR_*`. `terraform.tfvars` holds non-secret values only.
- Never change the module's `version` to a range, a branch or a local path, and never copy the
  module's code into this repository. An upgrade changes the `version` line, plus whatever the
  module's CHANGELOG asks for. Never type an image tag: the module chooses the images.
- Every change goes through a pull request. Never run `terraform apply` or `terraform destroy`
  from a laptop against an Install that CI owns.
- A plan runs whatever a pull request wrote, with the plan identity and its secrets. Never give
  the plan identity write access, and keep runners and agents ephemeral.
- If a plan or apply fails at the Key Vault, the runner is outside the install's network. Fix the
  runner, not the firewall.
- On Azure DevOps, add an Install's `pool` line to `.azure-pipelines/installs.yml` only once that
  pool exists.

## Checks

These need no Azure access and no secrets, only the Terraform Registry and GitHub. Run them
before you open a pull request:

```bash
terraform fmt -check -recursive
for r in deployments/*/network deployments/*/install; do terraform -chdir=$r init -backend=false && terraform -chdir=$r validate; done
terraform -chdir=deployments/prod/install test
terraform -chdir=deployments/prod/network test
for s in check_template_pin changed_installs check_runner_network ado_installs ado_apply_guard ado_plan_comment ado_module_upgrade; do python3 scripts/$s.py --selftest; done
python3 scripts/check_template_pin.py && python3 scripts/ado_installs.py check
```
