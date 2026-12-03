#!/usr/bin/env python3
"""Azure Pipelines: which Installs a change touches, and the Install list the pipelines run.

Azure Pipelines resolves service connections, variable groups, Environments and agent pools
when a run is queued, before any step runs. So the plan and apply pipelines cannot discover the
Installs at run time the way the GitHub workflows do: `.azure-pipelines/installs.yml` lists them,
one stage per Install, and each stage runs only when this script says its Install changed.

  ado_installs.py check             the list in .azure-pipelines/installs.yml names exactly the
                                    directories under deployments/
  ado_installs.py select [--all]    reads changed paths (one per line) on stdin and sets, for each
                                    listed Install, the output variables network_<install> and
                                    install_<install> to true or false

`select` runs `check` first, so a list that has drifted from deployments/ fails the plan or the
apply instead of leaving an Install unplanned in silence.

The selection rules are the GitHub workflows' (scripts/changed_installs.py), with
.azure-pipelines/ in place of .github/:

  - a change under deployments/<i>/network selects network/ of <i> only. It does not also select
    install/: on the first pull request the network does not exist yet, so install/'s subnet
    lookup would fail and block the merge;
  - a change under deployments/<i>/install selects install/ of <i>;
  - a change to .azure-pipelines/ or scripts/ selects every root of every Install;
  - --all (a manual run) selects every root of every Install.

network/ is selected only where deployments/<i>/network exists: a customer whose platform team
owns the spoke deletes it.

An Install's `pool` is the agent pool inside its network, which plans and applies install/.
Azure Pipelines refuses to queue a run that names a pool that does not exist, and the pool needs
the network that the first pull request creates, so an Install has no `pool` until its pool
exists, and installs.yml then leaves its install/ job out. A change under deployments/<i>/install
of an Install with no pool is an error, naming the line to add. When install/ was selected only
because everything was (a pipeline or script change, or a manual run), it is a warning and
install/ is not selected: there is nothing that could run it yet.

The list in installs.yml sits between the lines `# installs: begin` and `# installs: end`, one
entry per Install:

      - name: prod
        pool: masterly-prod             # once the pool exists
        # networkPool: my-hub-agents    (optional; Microsoft-hosted ubuntu-latest when absent)

Standard library only.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

INSTALL_NAME = re.compile(r"^[a-z][a-z0-9]{1,11}$")
ENTRY = re.compile(r"^\s*-\s*name:\s*(?P<name>\S+)\s*$")
FIELD = re.compile(r"^\s*(?P<key>pool|networkPool):\s*(?P<value>\S+)\s*$")
PIPELINE_DIRS = (".azure-pipelines", "scripts")


def listed_installs(installs_yml: Path) -> tuple[list[dict], list[str]]:
    """The entries between the markers, and any problem reading them."""
    if not installs_yml.is_file():
        return [], [f"{installs_yml.name}: not found"]
    lines = installs_yml.read_text().splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.strip() == "# installs: begin")
        end = next(i for i, l in enumerate(lines) if l.strip() == "# installs: end")
    except StopIteration:
        return [], [f"{installs_yml}: the '# installs: begin' and '# installs: end' lines are missing"]
    entries: list[dict] = []
    problems: list[str] = []
    for n, line in enumerate(lines[start + 1 : end], start=start + 2):
        text = line.split("#", 1)[0].rstrip() if not line.strip().startswith("#") else ""
        if not text.strip():
            continue
        m = ENTRY.match(text)
        if m:
            entries.append({"name": m.group("name"), "line": n})
            continue
        f = FIELD.match(text)
        if f and entries:
            entries[-1][f.group("key")] = f.group("value")
            continue
        problems.append(f"{installs_yml.name}:{n}: cannot read {line.strip()!r}")
    return entries, problems


def check(repo: Path) -> list[str]:
    installs_yml = repo / ".azure-pipelines" / "installs.yml"
    entries, problems = listed_installs(installs_yml)
    if problems and not entries:
        return problems
    deployments = repo / "deployments"
    on_disk = sorted(p.name for p in deployments.iterdir() if p.is_dir()) if deployments.is_dir() else []
    names = [e["name"] for e in entries]
    for e in entries:
        if not INSTALL_NAME.match(e["name"]):
            problems.append(
                f"installs.yml:{e['line']}: {e['name']!r} is not an Install name (2-12 lowercase "
                f"letters and digits, starting with a letter)"
            )
    for name in sorted(set(names)):
        if names.count(name) > 1:
            problems.append(f"installs.yml: {name} is listed {names.count(name)} times")
    for name in on_disk:
        if name not in names:
            problems.append(
                f"deployments/{name}/ is not listed in .azure-pipelines/installs.yml, so no "
                f"pipeline would plan or apply it: add it there"
            )
    for name in names:
        if name not in on_disk:
            problems.append(
                f"installs.yml lists {name}, but there is no deployments/{name}/ directory"
            )
    if not names and not problems:
        problems.append("installs.yml lists no Install")
    return problems


def select(repo: Path, paths: list[str], everything: bool):
    """{install: {"network": bool, "install": bool}}, errors and warnings."""
    entries, _ = listed_installs(repo / ".azure-pipelines" / "installs.yml")
    pools = {e["name"]: e.get("pool") for e in entries}
    chosen = {n: {"network": False, "install": False} for n in pools}
    direct = set()  # Installs whose install/ the change touches itself
    for path in paths:
        parts = path.strip().split("/")
        if not parts or not parts[0]:
            continue
        if parts[0] in PIPELINE_DIRS:
            everything = True
        elif parts[0] == "deployments" and len(parts) >= 3 and parts[1] in chosen:
            if parts[2] in ("network", "install"):
                chosen[parts[1]][parts[2]] = True
            if parts[2] == "install":
                direct.add(parts[1])
    if everything:
        for n in chosen:
            chosen[n] = {"network": True, "install": True}
    errors: list[str] = []
    warnings: list[str] = []
    for n, roots in chosen.items():
        if not (repo / "deployments" / n / "network").is_dir():
            roots["network"] = False
        if roots["install"] and not pools[n]:
            roots["install"] = False
            message = (
                f"deployments/{n}/install needs an agent pool inside the install's network, and "
                f"installs.yml names none for {n}: add 'pool: <its name>' under '- name: {n}' "
                f"once the pool exists (README.md, 'Azure DevOps', steps 4 and 5)"
            )
            if n in direct:
                errors.append(message)
            else:
                warnings.append(message + ". Its install/ is not planned or applied in this run")
    return chosen, errors, warnings


def selftest() -> int:
    failures: list[str] = []

    def expect(name, got, want):
        if got != want:
            failures.append(f"{name}: got {got}, want {want}")

    def repo_with(listing: str, installs=("prod", "nonprod"), network=True) -> Path:
        repo = Path(tempfile.mkdtemp())
        for i in installs:
            (repo / "deployments" / i / "install").mkdir(parents=True)
            if network:
                (repo / "deployments" / i / "network").mkdir(parents=True)
        (repo / ".azure-pipelines").mkdir()
        (repo / ".azure-pipelines" / "installs.yml").write_text(
            "parameters:\n  - name: installs\n    type: object\n    default:\n"
            f"      # installs: begin\n{listing}      # installs: end\n"
        )
        return repo

    both = (
        "      - name: prod\n        pool: masterly-prod\n"
        "      - name: nonprod # the second Install\n        pool: masterly-nonprod\n"
        "        networkPool: hub-agents\n"
    )
    repo = repo_with(both)
    expect("list matches disk", check(repo), [])
    entries, _ = listed_installs(repo / ".azure-pipelines" / "installs.yml")
    expect("fields read", entries[1].get("networkPool"), "hub-agents")
    expect("missing from list", len(check(repo_with("      - name: prod\n        pool: p\n"))), 1)
    expect("listed, not on disk",
           len(check(repo_with(both + "      - name: edge\n        pool: e\n"))), 1)
    expect("no pool yet is not a list problem",
           check(repo_with("      - name: prod\n      - name: nonprod\n        pool: p\n")), [])
    expect("bad name", len(check(repo_with(both + "      - name: Bad_Name\n        pool: x\n",
                                            installs=("prod", "nonprod", "Bad_Name")))), 1)
    expect("duplicate", len(check(repo_with(both + "      - name: prod\n        pool: masterly-prod\n"))), 1)
    expect("unreadable line", len(check(repo_with(both + "      - nme: typo\n"))), 1)
    no_markers = repo_with(both)
    (no_markers / ".azure-pipelines" / "installs.yml").write_text("parameters: []\n")
    expect("no markers", len(check(no_markers)), 1)

    sel, err, warn = select(repo, ["deployments/prod/install/main.tf"], False)
    expect("install only", (sel["prod"], err, warn), ({"network": False, "install": True}, [], []))
    expect("other Install untouched", sel["nonprod"], {"network": False, "install": False})
    sel, _, _ = select(repo, ["deployments/prod/network/main.tf"], False)
    expect("network selects network only", sel["prod"], {"network": True, "install": False})
    sel, _, _ = select(repo, [".azure-pipelines/templates/terraform.yml"], False)
    expect("pipeline change touches all", sel["nonprod"], {"network": True, "install": True})
    sel, _, _ = select(repo, ["scripts/ado_installs.py"], False)
    expect("script change touches all", sel["prod"], {"network": True, "install": True})
    sel, _, _ = select(repo, [".github/workflows/plan.yml", "README.md"], False)
    expect("GitHub workflows and docs touch none", sel["prod"], {"network": False, "install": False})
    sel, _, _ = select(repo, [], True)
    expect("--all", sel["prod"], {"network": True, "install": True})
    no_network = repo_with(both, network=False)
    sel, _, _ = select(no_network, [], True)
    expect("no network root", sel["prod"], {"network": False, "install": True})

    no_pool = repo_with("      - name: prod\n", installs=("prod",))
    sel, err, warn = select(no_pool, ["deployments/prod/network/terraform.tfvars"], False)
    expect("first pull request: network, no pool needed",
           (sel["prod"], err, warn), ({"network": True, "install": False}, [], []))
    sel, err, warn = select(no_pool, ["deployments/prod/install/terraform.tfvars"], False)
    expect("install/ change without a pool is an error",
           (sel["prod"]["install"], len(err), len(warn)), (False, 1, 0))
    sel, err, warn = select(no_pool, [], True)
    expect("everything without a pool warns and skips install/",
           (sel["prod"], len(err), len(warn)), ({"network": True, "install": False}, 0, 1))

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    args = sys.argv[1:]
    if args == ["--selftest"]:
        return selftest()
    repo = Path(__file__).resolve().parent.parent
    if not args or args[0] not in ("check", "select"):
        print(__doc__.split("\n\n")[2])
        return 2
    problems = check(repo)
    for p in problems:
        print(f"##vso[task.logissue type=error]{p}")
    if problems:
        return 1
    if args[0] == "check":
        print("OK: .azure-pipelines/installs.yml lists every Install under deployments/")
        return 0
    chosen, errors, warnings = select(repo, sys.stdin.read().splitlines(), "--all" in args)
    for w in warnings:
        print(f"##vso[task.logissue type=warning]{w}")
    for e in errors:
        print(f"##vso[task.logissue type=error]{e}")
    if errors:
        return 1
    for name, roots in chosen.items():
        for root, on in roots.items():
            value = "true" if on else "false"
            print(f"##vso[task.setvariable variable={root}_{name};isOutput=true]{value}")
            print(f"{name}/{root}: {'selected' if on else 'not selected'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
