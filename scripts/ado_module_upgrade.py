#!/usr/bin/env python3
"""Azure Pipelines: propose Masterly module upgrades as pull requests, in place of Dependabot.

Azure DevOps has no Dependabot. `.azure-pipelines/module-upgrade.yml` runs this daily. For each
Install whose deployments/<install>/install/main.tf pins the Masterly module below the newest
version that has been published on the Terraform Registry for at least --cooldown-days (7, as
in .github/dependabot.yml), it:

  1. creates the branch masterly-upgrade/<install>/module-<version> from main, changing only the
     `version` line of that Install's module block, the same shape as a Dependabot bump;
  2. opens a pull request into main naming every version the bump crosses, with the module's
     CHANGELOG, which says what each version needs from you.

One pull request per Install, so non-production can be upgraded first. A version whose branch
already has a pull request is left alone, whether that pull request is open, completed or
abandoned: abandoning it is how you decline a version, as closing a Dependabot pull request is.

  ado_module_upgrade.py [--dry-run] [--cooldown-days N] [--registry FILE]

--dry-run prints what it would propose and touches nothing. --registry reads {version: date}
from a file instead of the registry (as scripts/check_template_pin.py does).

It acts as the identity of the Azure DevOps service connection masterly-module-upgrade, whose
token the pipeline passes in ADO_TOKEN. That identity needs Contribute, Create branch and
Contribute to pull requests on this repository; the project's build service needs none of them
(README.md, "Azure DevOps", step 6). The pull request it opens runs the plan and validate
pipelines through main's branch policy, like any other.

A branch it pushed earlier whose pull request was never opened (a failed call, a missing
permission) gets its pull request on the next run.

Reads SYSTEM_COLLECTIONURI, SYSTEM_TEAMPROJECTID, BUILD_REPOSITORY_ID and ADO_TOKEN.
Standard library only; it reuses scripts/check_template_pin.py for the registry and the pin.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHANGELOG = "https://github.com/masterly-data/terraform-azurerm-masterly/blob/main/CHANGELOG.md"
AUTHOR = ("Masterly module upgrade", "module-upgrade@pipelines.invalid")


def _pin_module():
    sys.dont_write_bytecode = True  # no __pycache__ left in the working tree
    spec = importlib.util.spec_from_file_location("check_template_pin", HERE / "check_template_pin.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


pin = _pin_module()


def target_version(current: str, registry: dict, cooldown_days: int, today: datetime.date) -> str | None:
    """The newest published version above `current` that is at least cooldown_days old."""
    ready = [
        v for v, published in registry.items()
        if pin.EXACT.match(v)
        and pin.semver(v) > pin.semver(current)
        and (today - published).days >= cooldown_days
    ]
    return max(ready, key=pin.semver) if ready else None


def crossed(current: str, target: str, registry: dict) -> list[str]:
    return sorted(
        (v for v in registry
         if pin.EXACT.match(v) and pin.semver(current) < pin.semver(v) <= pin.semver(target)),
        key=pin.semver,
    )


def bump(main_tf: str, target: str) -> str:
    """main.tf with the Masterly module's version line, and nothing else, set to target."""
    for m in pin.MODULE_RE.finditer(main_tf):
        body = m.group("body")
        s = pin.SOURCE_RE.search(body)
        if not s or s.group("v") != pin.SOURCE:
            continue
        new_body, n = pin.VERSION_RE.subn(
            lambda vm: vm.group(0).replace(f'"{vm.group("v")}"', f'"{target}"'), body, count=1
        )
        if n != 1:
            raise ValueError("the Masterly module block has no version line")
        return main_tf[: m.start("body")] + new_body + main_tf[m.end("body") :]
    raise ValueError(f'no module with source = "{pin.SOURCE}"')


def proposals(repo: Path, registry: dict, cooldown_days: int, today: datetime.date) -> list[dict]:
    out = []
    for main_tf in sorted(repo.glob("deployments/*/install/main.tf")):
        install = main_tf.parent.parent.name
        current = pin.pinned_version(main_tf.read_text())
        if not current or not pin.EXACT.match(current):
            print(f"{install}: no exact Masterly module version to upgrade from ({current!r}); skipped")
            continue
        target = target_version(current, registry, cooldown_days, today)
        if not target:
            print(f"{install}: module {current} is current (cooldown {cooldown_days} days)")
            continue
        out.append({
            "install": install,
            "path": str(main_tf.relative_to(repo)),
            "from": current,
            "to": target,
            "crossed": crossed(current, target, registry),
            "branch": f"masterly-upgrade/{install}/module-{target}",
        })
    return out


def description(p: dict) -> str:
    versions = ", ".join(p["crossed"])
    return (
        f"Upgrades the Masterly module for the `{p['install']}` Install from {p['from']} to "
        f"{p['to']}, crossing {versions}.\n\n"
        f"Before you complete this pull request:\n\n"
        f"1. Read the module's CHANGELOG for every version above: {CHANGELOG}\n"
        f"2. Make any change it asks for in this same pull request.\n"
        f"3. Upgrade non-production first when you have more than one Install.\n"
        f"4. Read the plan this pull request's plan pipeline posts.\n\n"
        f"If validate fails on `.terraform.lock.hcl`, the new version raised a provider floor: run "
        f"`terraform init -backend=false -upgrade` and "
        f"`terraform providers lock -platform=linux_amd64 -platform=darwin_arm64` in "
        f"`{Path(p['path']).parent}` and push the lock file to this branch.\n\n"
        f"Opened by `.azure-pipelines/module-upgrade.yml`. Abandon it to decline this version: "
        f"the branch stays, and the pipeline will not propose this version again."
    )[:4000]


class Repo:
    """The few Azure Repos calls this needs, as the pipeline's build service."""

    def __init__(self) -> None:
        self.base = (
            f"{os.environ['SYSTEM_COLLECTIONURI'].rstrip('/')}/{os.environ['SYSTEM_TEAMPROJECTID']}"
            f"/_apis/git/repositories/{os.environ['BUILD_REPOSITORY_ID']}"
        )
        self.token = os.environ.get("ADO_TOKEN", "")
        if not self.token:
            raise RuntimeError(
                "ADO_TOKEN is empty: run this from module-upgrade.yml, which signs in through the "
                "masterly-module-upgrade service connection"
            )

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"{self.base}/{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - the organization's own URL
            return json.loads(r.read() or b"{}")

    def branch_exists(self, branch: str) -> bool:
        q = urllib.parse.quote(f"heads/{branch}", safe="/")
        refs = self.call("GET", f"refs?filter={q}&api-version=7.1").get("value", [])
        return any(r.get("name") == f"refs/heads/{branch}" for r in refs)

    def has_pull_request(self, branch: str) -> bool:
        """Any pull request from this branch, open, completed or abandoned."""
        ref = urllib.parse.quote(f"refs/heads/{branch}", safe="")
        prs = self.call(
            "GET",
            f"pullrequests?searchCriteria.sourceRefName={ref}&searchCriteria.status=all"
            f"&api-version=7.1",
        ).get("value", [])
        return bool(prs)

    def open_pull_request(self, p: dict) -> int:
        pr = self.call("POST", "pullrequests?api-version=7.1", {
            "sourceRefName": f"refs/heads/{p['branch']}",
            "targetRefName": "refs/heads/main",
            "title": f"chore({p['install']}): Masterly module {p['from']} to {p['to']}",
            "description": description(p),
        })
        return int(pr.get("pullRequestId", 0))


def git(*args: str, token: str | None = None) -> None:
    env = dict(os.environ)
    if token:
        # The token reaches git through its environment, not its command line or .git/config.
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: bearer {token}",
        })
    subprocess.run(["git", *args], check=True, env=env)


def push_branch(repo_dir: Path, p: dict, token: str) -> None:
    name, email = AUTHOR
    git("-C", str(repo_dir), "checkout", "-q", "-b", p["branch"], "origin/main")
    main_tf = repo_dir / p["path"]
    main_tf.write_text(bump(main_tf.read_text(), p["to"]))
    git("-C", str(repo_dir), "add", p["path"])
    git(
        "-C", str(repo_dir), "-c", f"user.name={name}", "-c", f"user.email={email}",
        "commit", "-q", "-m", f"chore({p['install']}): Masterly module {p['from']} to {p['to']}",
    )
    git("-C", str(repo_dir), "push", "-q", "origin", f"HEAD:refs/heads/{p['branch']}", token=token)
    git("-C", str(repo_dir), "checkout", "-q", "--detach", "origin/main")


def selftest() -> int:
    failures: list[str] = []
    d = datetime.date

    def expect(name, got, want):
        if got != want:
            failures.append(f"{name}: got {got!r}, want {want!r}")

    reg = {"0.22.0": d(2026, 9, 1), "0.23.0": d(2026, 10, 1), "0.24.0": d(2026, 11, 1),
           "0.25.0": d(2026, 11, 10)}
    expect("newest past cooldown", target_version("0.22.0", reg, 7, d(2026, 11, 13)), "0.24.0")
    expect("all past cooldown", target_version("0.22.0", reg, 7, d(2026, 11, 20)), "0.25.0")
    expect("current", target_version("0.25.0", reg, 7, d(2026, 12, 1)), None)
    expect("only newer within cooldown", target_version("0.24.0", reg, 7, d(2026, 11, 13)), None)
    expect("crossed", crossed("0.22.0", "0.24.0", reg), ["0.23.0", "0.24.0"])

    main_tf = (
        'module "other" {\n  source  = "example/other/azurerm"\n  version = "1.0.0"\n}\n\n'
        'module "masterly" {\n  # A published version, exact.\n'
        '  source  = "masterly-data/masterly/azurerm"\n  version = "0.23.0"\n\n'
        '  mode = "production"\n}\n'
    )
    bumped = bump(main_tf, "0.24.0")
    expect("bumps the Masterly module", pin.pinned_version(bumped), "0.24.0")
    expect("leaves other modules", '  version = "1.0.0"' in bumped, True)
    expect("changes one line only",
           sum(a != b for a, b in zip(main_tf.splitlines(), bumped.splitlines())), 1)
    try:
        bump('module "x" {\n  source = "example/x/azurerm"\n}\n', "0.24.0")
        failures.append("no Masterly module: expected an error")
    except ValueError:
        pass

    repo = Path(tempfile.mkdtemp())
    for i, v in (("prod", "0.23.0"), ("nonprod", "0.24.0")):
        r = repo / "deployments" / i / "install"
        r.mkdir(parents=True)
        (r / "main.tf").write_text(main_tf.replace('"0.23.0"', f'"{v}"'))
    got = proposals(repo, reg, 7, d(2026, 11, 13))
    expect("one proposal per Install that is behind", [p["install"] for p in got], ["prod"])
    expect("branch name", got[0]["branch"] if got else None, "masterly-upgrade/prod/module-0.24.0")
    expect("description names the CHANGELOG", CHANGELOG in description(got[0]) if got else False, True)

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--cooldown-days", type=int, default=7)
    ap.add_argument("--registry", help="a local JSON {version: YYYY-MM-DD} instead of the registry")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    repo_dir = HERE.parent
    try:
        registry = pin.load_registry(a.registry)
    except (urllib.error.URLError, ValueError, KeyError) as e:
        print(f"##vso[task.logissue type=error]could not read the module's versions from the "
              f"Terraform Registry: {e}")
        return 1
    found = proposals(repo_dir, registry, a.cooldown_days, datetime.date.today())
    if not found:
        print("Nothing to propose.")
        return 0
    if a.dry_run:
        for p in found:
            print(f"would propose {p['branch']}: {p['from']} to {p['to']} ({', '.join(p['crossed'])})")
        return 0
    try:
        azure_repos = Repo()
        git("-C", str(repo_dir), "fetch", "-q", "origin", "main", token=azure_repos.token)
        for p in found:
            if azure_repos.branch_exists(p["branch"]):
                if azure_repos.has_pull_request(p["branch"]):
                    print(f"{p['branch']} has a pull request already (open, completed or "
                          f"abandoned); not proposing it again")
                    continue
                print(f"{p['branch']} exists with no pull request; opening one")
            else:
                push_branch(repo_dir, p, azure_repos.token)
            number = azure_repos.open_pull_request(p)
            print(f"Opened pull request {number}: {p['install']} {p['from']} to {p['to']}")
    except urllib.error.HTTPError as e:
        hint = (
            " Give the masterly-module-upgrade identity Contribute, Create branch and Contribute "
            "to pull requests on this repository (README.md, 'Azure DevOps', step 6)."
            if e.code in (401, 403)
            else ""
        )
        print(f"##vso[task.logissue type=error]Azure Repos refused a call (HTTP {e.code}).{hint}")
        return 1
    except (urllib.error.URLError, RuntimeError, subprocess.CalledProcessError, ValueError) as e:
        print(f"##vso[task.logissue type=error]{e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
