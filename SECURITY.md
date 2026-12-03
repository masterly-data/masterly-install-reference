# Security policy

Thank you for taking the time to report a problem. This repository is what customers copy to run
a self-hosted Masterly install: its workflows decide who can plan and apply, with which
identities and secrets. A flaw here is copied into every repository created from it, so we would
much rather hear from you privately first.

## Reporting a vulnerability

**Please do not open a public issue.** A public report is visible to everyone whose repository
was created from this one before any of them can act on it.

Use either of these instead:

1. **GitHub private vulnerability reporting** (preferred): the **Report a vulnerability** button
   on this repository's [Security tab](https://github.com/masterly-data/masterly-install-reference/security).
   It opens a private draft advisory only you and the maintainers can see, and it keeps the
   discussion attached to the code.
2. **Email**: [christer.larsson@masterlydata.com](mailto:christer.larsson@masterlydata.com),
   with `SECURITY` in the subject line.

Please do not use `support@` or `privacy@` for vulnerability reports. They are real addresses
handled on a normal support rhythm, which is the wrong one for this.

## What to include

Whatever you have. A partial report is worth sending: we would rather triage something thin than
never hear about it. If you can, the most useful things are:

- The commit of this repository, and the workflow, pipeline or root the problem is in.
- What an attacker gains, and who has to be who for it to work (a fork's pull request, a
  repository collaborator, someone holding the plan identity).
- Steps to reproduce, with any real secrets, subscription ids or tenant ids removed.

## What to expect

Masterly is a small team, so these are windows we can actually hold rather than aspirational ones:

| | |
|---|---|
| Acknowledgement | Within **5 business days** |
| Initial assessment | Within **10 business days**: severity, whether we can reproduce it, and a rough plan |
| Fix and disclosure | By agreement with you. We will tell you when a fix ships and credit you unless you would rather we did not |

If you have not heard back inside the acknowledgement window, please assume the message went
astray and send it again. Persistence is welcome, not a nuisance.

## Scope

**In scope**: this repository, meaning the Terraform roots under `deployments/`, the GitHub
workflows, the Azure Pipelines and the scripts.

Especially interesting: a way for a pull request to reach an apply identity, an Environment's
secrets or state it should not; a secret that reaches a log, a plan comment or an artifact; and a
way around a guard, such as the check that refuses a runner outside the install's network or the
apply job's refusal of a commit no pull request carried.

**Elsewhere**: a flaw in the Masterly Terraform module itself belongs to
[`terraform-azurerm-masterly`](https://github.com/masterly-data/terraform-azurerm-masterly/security),
by the same route. If you are not sure which, report it here and we will route it.

**Out of scope**: an install you or your organisation runs, and your own repository created from
this one. Those live under your own controls. If you believe a Masterly-operated service is
affected, say so in the report and we will route it.

## Supported versions

Fixes land on `main`. A repository created from this one is a copy, not a fork that follows it:
we publish the fix and say what changed, and each repository takes it in by pull request.
