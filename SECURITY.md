# Security policy

Repositories created from this one copy its workflows, pipelines and scripts, so a flaw here
reaches every one of them. Please report it privately.

## Reporting a vulnerability

**Do not open a public issue.** Use either of these:

1. **GitHub private vulnerability reporting** (preferred): the **Report a vulnerability** button
   on this repository's [Security tab](https://github.com/masterly-data/masterly-install-reference/security).
2. **Email** [christer.larsson@masterlydata.com](mailto:christer.larsson@masterlydata.com), with
   `SECURITY` in the subject line.

A partial report is welcome. The most useful details are:

- the commit and the file;
- what an attacker gains, and from where (a pull request, a collaborator, the plan identity);
- the steps to reproduce, with any real secrets or ids removed.

## What to expect

| | |
|---|---|
| Acknowledgement | Within 5 business days |
| Initial assessment | Within 10 business days |
| Fix and disclosure | By agreement with you, with credit unless you decline it |

If you hear nothing within the acknowledgement window, please send it again.

## Scope

This repository's Terraform roots, workflows, pipelines and scripts are in scope. A flaw in the
module itself belongs to
[`terraform-azurerm-masterly`](https://github.com/masterly-data/terraform-azurerm-masterly/security).
If you are not sure which, report it here.

Your own install, and your own repository created from this one, are under your own controls.
Fixes land on `main`, and each repository created from this one takes them in by pull request.
