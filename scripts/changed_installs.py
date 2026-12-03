#!/usr/bin/env python3
"""Work out which Installs a change touches, and which runner applies each one's install/ root.

Reads changed paths (one per line) on stdin and the repository's Actions variables as JSON in
the VARS_JSON environment variable (the workflow passes `toJSON(vars)`). Writes two JSON
matrices to $GITHUB_OUTPUT, or to stdout when that is unset:

  network  [{"install": "prod"}, ...]                     roots under deployments/<i>/network
  install  [{"install": "prod", "runner": "<label>"}, ...] roots under deployments/<i>/install

A change under network/ selects network/ only. It does not also select install/: on the first
pull request the network does not exist yet, so install/'s subnet lookup would fail and block the
merge. The subnet names are fixed, so a network change does not change what install/ reads. A
change to the workflows or scripts touches every Install. --all selects every Install (workflow_dispatch).

The runner for an Install is the Actions variable MASTERLY_RUNNER_<INSTALL> (upper case), or
MASTERLY_RUNNER when that is unset. An Install whose install/ root is selected but has no runner
is an error: production writes to a private-endpoint-only Key Vault, so a GitHub-hosted runner
would fail at the vault, part-way through the apply. Failing here names the variable instead.

Standard library only.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path


def installs_on_disk(repo: Path) -> list[str]:
    return sorted(p.name for p in (repo / "deployments").iterdir() if p.is_dir())


def select(paths: list[str], on_disk: list[str], everything: bool) -> tuple[set[str], set[str]]:
    network: set[str] = set()
    install: set[str] = set()
    for path in paths:
        parts = path.strip().split("/")
        if not parts or not parts[0]:
            continue
        if parts[0] in (".github", "scripts"):
            everything = True
        elif parts[0] == "deployments" and len(parts) >= 3 and parts[1] in on_disk:
            if parts[2] == "network":
                network.add(parts[1])
            elif parts[2] == "install":
                install.add(parts[1])
    if everything:
        network = set(on_disk)
        install = set(on_disk)
    return network, install


def resolve(repo: Path, paths: list[str], variables: dict, everything: bool):
    on_disk = installs_on_disk(repo)
    network, install = select(paths, on_disk, everything)
    network = {i for i in network if (repo / "deployments" / i / "network").is_dir()}
    errors = []
    install_matrix = []
    for i in sorted(install):
        runner = variables.get(f"MASTERLY_RUNNER_{i.upper()}") or variables.get("MASTERLY_RUNNER")
        if not runner:
            errors.append(
                f"deployments/{i}/install needs a runner inside the install's network: set the "
                f"Actions variable MASTERLY_RUNNER_{i.upper()} or MASTERLY_RUNNER (README.md, "
                f"'The runner')"
            )
            continue
        install_matrix.append({"install": i, "runner": runner})
    return [{"install": i} for i in sorted(network)], install_matrix, errors


def selftest() -> int:
    repo = Path(tempfile.mkdtemp())
    for i in ("prod", "nonprod"):
        (repo / "deployments" / i / "network").mkdir(parents=True)
        (repo / "deployments" / i / "install").mkdir(parents=True)
    v = {"MASTERLY_RUNNER": "masterly-runner"}
    failures = []

    def expect(name, got, want):
        if got != want:
            failures.append(f"{name}: got {got}, want {want}")

    n, i, e = resolve(repo, ["deployments/prod/install/main.tf"], v, False)
    expect("install only", (n, [x["install"] for x in i], e), ([], ["prod"], []))
    n, i, e = resolve(repo, ["deployments/prod/network/main.tf"], v, False)
    expect("network selects network only",
           ([x["install"] for x in n], [x["install"] for x in i], e), (["prod"], [], []))
    n, i, e = resolve(repo, [".github/workflows/plan.yml"], v, False)
    expect("workflow touches all", len(i), 2)
    n, i, e = resolve(repo, ["README.md"], v, False)
    expect("docs touch none", (n, i, e), ([], [], []))
    n, i, e = resolve(repo, ["deployments/prod/install/main.tf"], {}, False)
    expect("no runner is an error", (len(i), len(e)), (0, 1))
    n, i, e = resolve(repo, ["deployments/prod/install/main.tf"],
                      {"MASTERLY_RUNNER_PROD": "a", "MASTERLY_RUNNER": "b"}, False)
    expect("per-install runner wins", i[0]["runner"], "a")

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    repo = Path(__file__).resolve().parent.parent
    variables = json.loads(os.environ.get("VARS_JSON") or "{}")
    paths = sys.stdin.read().splitlines()
    network, install, errors = resolve(repo, paths, variables, "--all" in sys.argv)
    for e in errors:
        print(f"::error::{e}")
    out = f"network={json.dumps(network)}\ninstall={json.dumps(install)}\n"
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a") as f:
            f.write(out)
    print(out, end="")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
