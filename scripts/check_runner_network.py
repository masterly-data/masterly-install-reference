#!/usr/bin/env python3
"""Refuse to plan or apply install/ from a runner outside the install's network.

In production the install's Key Vault has no public endpoint, and Terraform reads and writes
the install's secrets in it on every plan, apply and destroy. From outside the network the vault
answers 403 ForbiddenByConnection. On a first apply that happens only after Postgres, Redis and
Service Bus have been created and are billing, and the error names the vault, not the runner.
This check fails in the first second instead, and says why.

  check_runner_network.py <install>

The allowed networks for an Install are, in order:

  1. The CI variable MASTERLY_RUNNER_NETWORKS_<INSTALL> or MASTERLY_RUNNER_NETWORKS (an Actions
     variable on GitHub, a pipeline or variable-group variable on Azure DevOps): comma-separated
     CIDRs. Set it when the runner sits in a network peered with the install's, or when your
     platform team owns the network and there is no network/ root.
  2. Otherwise address_space in deployments/<install>/network/terraform.tfvars: every CIDR in
     its list (or the single string an older copy of this template has).

The variables arrive as JSON in VARS_JSON (the GitHub workflow passes `toJSON(vars)`; the Azure
pipeline builds it from the step's environment). The runner's
addresses are its local IPv4 addresses. The check passes when any of them is in an allowed
network, and fails, naming both sides, when none is.

It proves the runner is in the right address range, not that DNS resolves the vault to its
private endpoint. A runner in the VNet with broken private DNS still fails at the vault, with
the same 403.

Standard library only.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

# address_space = ["10.40.0.0/24", "10.40.1.0/28"], on one line or several, or the single string
# "10.20.0.0/21" of an older copy of this template.
ADDRESS_SPACE_RE = re.compile(r'^\s*address_space\s*=\s*(?P<v>\[[^\]]*\]|"[^"]*")', re.M)
QUOTED_RE = re.compile(r'"([^"]*)"')


def runner_addresses() -> list[ipaddress.IPv4Address]:
    found: set[str] = set()
    # The address the kernel would use to reach Azure's platform address. A UDP connect sends
    # nothing; it only asks the routing table which source address it would pick.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("168.63.129.16", 53))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    # Every address on the host, for a runner with more than one interface.
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5)
        found.update(out.stdout.split())
    except (OSError, subprocess.SubprocessError):
        pass
    addrs = []
    for a in found:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.version == 4 and not ip.is_loopback:
            addrs.append(ip)
    return sorted(addrs)


def allowed_networks(repo: Path, install: str, variables: dict) -> tuple[list, str]:
    raw = variables.get(f"MASTERLY_RUNNER_NETWORKS_{install.upper()}") or variables.get(
        "MASTERLY_RUNNER_NETWORKS"
    )
    if raw:
        source = "the CI variable MASTERLY_RUNNER_NETWORKS"
        cidrs = [c.strip() for c in raw.split(",") if c.strip()]
    else:
        tfvars = repo / "deployments" / install / "network" / "terraform.tfvars"
        m = ADDRESS_SPACE_RE.search(tfvars.read_text()) if tfvars.is_file() else None
        if not m:
            return [], (
                f"no network to check against: set the CI variable "
                f"MASTERLY_RUNNER_NETWORKS_{install.upper()} (or MASTERLY_RUNNER_NETWORKS) to "
                f"the CIDRs your runner is in, or give {tfvars.relative_to(repo)} an address_space"
            )
        source = f"address_space in deployments/{install}/network/terraform.tfvars"
        # Drop comments on each line of a list written over several lines, then take the strings.
        value = "\n".join(line.split("#", 1)[0] for line in m.group("v").splitlines())
        cidrs = QUOTED_RE.findall(value)
        if not cidrs:
            return [], f"{source} lists no CIDR"
    nets = []
    for c in cidrs:
        try:
            nets.append(ipaddress.ip_network(c, strict=False))
        except ValueError:
            return [], f"{source} holds {c!r}, which is not a CIDR"
    return nets, source


def check(repo: Path, install: str, variables: dict, addrs: list) -> str | None:
    nets, source = allowed_networks(repo, install, variables)
    if not nets:
        return source
    if any(a in n for a in addrs for n in nets):
        return None
    shown = ", ".join(map(str, addrs)) or "none found"
    allowed = ", ".join(map(str, nets))
    return (
        f"this runner is not inside the install's network (its addresses: {shown}; allowed, "
        f"from {source}: {allowed}). In production the Key Vault is reachable only from inside "
        f"it, so this plan or apply would fail at the vault with 403 ForbiddenByConnection, "
        f"after creating paid resources. Run install/ on a runner in the runner subnet "
        f"(README.md, 'The runner', or docs/azure-devops.md, step 4, for an agent pool)"
    )


def selftest() -> int:
    repo = Path(tempfile.mkdtemp())
    net = repo / "deployments" / "prod" / "network"
    net.mkdir(parents=True)
    (net / "terraform.tfvars").write_text('install = "prod"\naddress_space = "10.20.0.0/21"\n')
    (repo / "deployments" / "edge" / "install").mkdir(parents=True)
    ip = ipaddress.ip_address
    failures = []

    def expect(name, result, ok):
        if (result is None) != ok:
            failures.append(f"{name}: expected {'pass' if ok else 'fail'}, got {result!r}")

    expect("runner subnet", check(repo, "prod", {}, [ip("10.20.3.4")]), True)
    expect("hosted runner", check(repo, "prod", {}, [ip("10.1.0.4")]), False)
    expect("no address", check(repo, "prod", {}, []), False)
    expect("one of several", check(repo, "prod", {}, [ip("172.17.0.1"), ip("10.20.3.4")]), True)
    peered = {"MASTERLY_RUNNER_NETWORKS": "10.90.0.0/24, 10.20.0.0/21"}
    expect("peered network", check(repo, "prod", peered, [ip("10.90.0.7")]), True)
    expect("per-install wins",
           check(repo, "prod", {"MASTERLY_RUNNER_NETWORKS_PROD": "10.9.0.0/24", **peered},
                 [ip("10.90.0.7")]), False)
    expect("no network root, no variable", check(repo, "edge", {}, [ip("10.20.3.4")]), False)
    expect("bad CIDR", check(repo, "prod", {"MASTERLY_RUNNER_NETWORKS": "nope"}, [ip("10.20.3.4")]),
           False)

    # A list: a /24 for the environments and the runner, and a /28 for the private endpoints.
    (net / "terraform.tfvars").write_text(
        'address_space = ["10.40.0.0/24", "10.40.1.0/28"]\n'
        '# address_space = ["10.99.0.0/16"]\n'
    )
    expect("list, runner in the /24", check(repo, "prod", {}, [ip("10.40.0.200")]), True)
    expect("list, in the /28", check(repo, "prod", {}, [ip("10.40.1.5")]), True)
    expect("list, outside both", check(repo, "prod", {}, [ip("10.40.2.5")]), False)
    expect("list, a commented-out line is ignored", check(repo, "prod", {}, [ip("10.99.0.5")]), False)
    (net / "terraform.tfvars").write_text(
        'address_space = [\n  "10.40.0.0/24", # environments and runner\n'
        '  "10.40.1.0/28", # "private endpoints"\n]\n'
    )
    expect("list over several lines", check(repo, "prod", {}, [ip("10.40.1.5")]), True)
    expect("list over several lines, outside", check(repo, "prod", {}, [ip("10.41.0.5")]), False)
    (net / "terraform.tfvars").write_text('address_space = []\n')
    expect("empty list", check(repo, "prod", {}, [ip("10.40.0.5")]), False)

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    if len(sys.argv) != 2:
        print(__doc__.split("\n\n")[1])
        return 2
    install = sys.argv[1]
    repo = Path(__file__).resolve().parent.parent
    variables = json.loads(os.environ.get("VARS_JSON") or "{}")
    addrs = runner_addresses()
    problem = check(repo, install, variables, addrs)
    if problem:
        print(f"::error::{problem}")
        return 1
    print(f"OK: runner {', '.join(map(str, addrs))} is inside the install's network")
    return 0


if __name__ == "__main__":
    sys.exit(main())
