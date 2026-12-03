#!/usr/bin/env python3
"""Check that every Install in this repository pins what the module's MANIFEST.json says.

For each deployments/<install>/install/ root:

  1. main.tf pins `masterly-data/masterly/azurerm` to an exact version, and that version is
     published on the Terraform Registry. MANIFEST.json alone is not enough: a release commit
     lands on the module's main before its tag is published.
  2. Before 0.23.0, which added release_channel, the module needs the image pair, and
     terraform.tfvars must name the one MANIFEST.json records for that version. From 0.23.0 the
     module takes the images itself; a root may still name them, and if it does they must match.
  3. With --require-latest, the version is the newest one published on the registry, once that
     version has been published for longer than --grace-days (14: Dependabot's 7-day cooldown
     plus time for the bump to be tested and merged). The template repository runs this; a
     repository created from the template does not have to, because upgrading is your decision.
     Dependabot proposes each new version as a pull request.

Candidate mode. Masterly's release testing applies an unpublished release candidate through a
repository created from this template, with the module's `source` rewritten to the candidate's
git reference. Only then, and only with the Actions variable MASTERLY_TEMPLATE_CANDIDATE_REF set to
that exact reference (CANDIDATE_REF in the environment), the check accepts
  source = "git::https://github.com/masterly-data/terraform-azurerm-masterly.git?ref=<that ref>"
with no version line, and checks nothing else about the pin. A git source without the variable,
or with a different reference, fails as any other unpublished source does.

--write rewrites the two image lines in terraform.tfvars to the pair for the pinned version,
which is what a Dependabot module bump needs next. It never changes the version itself.

Standard library only. Exit 0 when everything holds, 1 with one line per problem otherwise.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

REGISTRY_URL = "https://registry.terraform.io/v1/modules/masterly-data/masterly/azurerm"
# The first module version with release_channel, from which the module chooses the images.
RELEASE_CHANNEL_SINCE = (0, 23, 0)
MANIFEST_URL = (
    "https://raw.githubusercontent.com/masterly-data/terraform-azurerm-masterly/main/MANIFEST.json"
)
SOURCE = "masterly-data/masterly/azurerm"

MODULE_RE = re.compile(r'module\s+"[^"]+"\s*\{(?P<body>.*?)\n\}', re.S)
SOURCE_RE = re.compile(r'^\s*source\s*=\s*"(?P<v>[^"]+)"', re.M)
VERSION_RE = re.compile(r'^\s*version\s*=\s*"(?P<v>[^"]+)"', re.M)
IMAGE_RE = {
    role: re.compile(rf'^(?P<lead>\s*{role}_image\s*=\s*)"(?P<v>[^"]*)"', re.M)
    for role in ("api", "frontend")
}
EXACT = re.compile(r"^\d+\.\d+\.\d+$")


def load_manifest(path: str | None) -> dict:
    if path:
        return json.loads(Path(path).read_text())
    with urllib.request.urlopen(MANIFEST_URL, timeout=30) as r:  # noqa: S310 - fixed https URL
        return json.loads(r.read())


def semver(v: str) -> tuple[int, int, int]:
    a, b, c = v.split(".")
    return int(a), int(b), int(c)


def load_registry(path: str | None) -> dict:
    """{version: published date} for every version the registry publishes."""
    if path:
        return {k: datetime.date.fromisoformat(v) for k, v in json.loads(Path(path).read_text()).items()}
    with urllib.request.urlopen(f"{REGISTRY_URL}/versions", timeout=30) as r:  # noqa: S310
        versions = [v["version"] for v in json.loads(r.read())["modules"][0]["versions"]]
    out = {}
    for v in versions:
        with urllib.request.urlopen(f"{REGISTRY_URL}/{v}", timeout=30) as r:  # noqa: S310
            out[v] = datetime.date.fromisoformat(json.loads(r.read())["published_at"][:10])
    return out


CANDIDATE_SOURCE = "git::https://github.com/masterly-data/terraform-azurerm-masterly.git?ref={ref}"


def module_sources(main_tf: str) -> list[tuple[str, str | None]]:
    """(source, version or None) for every module block."""
    out = []
    for m in MODULE_RE.finditer(main_tf):
        body = m.group("body")
        s = SOURCE_RE.search(body)
        v = VERSION_RE.search(body)
        if s:
            out.append((s.group("v"), v.group("v") if v else None))
    return out


def pinned_version(main_tf: str) -> str | None:
    for source, version in module_sources(main_tf):
        if source == SOURCE:
            return version or ""
    return None


def check_root(
    root: Path,
    manifest: dict,
    registry: dict,
    require_latest: bool,
    write: bool,
    grace_days: int,
    today: datetime.date,
    candidate_ref: str | None = None,
) -> list[str]:
    problems: list[str] = []
    main_tf = (root / "main.tf").read_text()
    if candidate_ref:
        want = CANDIDATE_SOURCE.format(ref=candidate_ref)
        if any(src == want and ver is None for src, ver in module_sources(main_tf)):
            return []
        return [f"{root}/main.tf: candidate mode expects source = \"{want}\" and no version line"]
    version = pinned_version(main_tf)
    if version is None:
        return [f"{root}/main.tf: no module with source = \"{SOURCE}\""]
    if not EXACT.match(version):
        return [f"{root}/main.tf: version \"{version}\" is not an exact X.Y.Z"]
    if version not in registry:
        return [f"{root}/main.tf: version {version} is not published on the Terraform Registry"]
    releases = manifest.get("releases", {})
    if version not in releases:
        return [f"{root}/main.tf: version {version} has no entry in the module's MANIFEST.json"]
    latest = max(registry, key=semver)
    if require_latest and version != latest:
        age = (today - registry[latest]).days
        if age > grace_days:
            problems.append(
                f"{root}/main.tf: pins {version}; {latest} has been published for {age} days "
                f"(since {registry[latest]})"
            )

    tfvars_path = root / "terraform.tfvars"
    tfvars = tfvars_path.read_text()
    images = releases[version].get("images", {})
    module_chooses = semver(version) >= RELEASE_CHANNEL_SINCE
    for role, rx in IMAGE_RE.items():
        want = images.get(role)
        m = rx.search(tfvars)
        if not m:
            if not module_chooses:
                problems.append(
                    f"{tfvars_path}: no {role}_image line (release {version} needs {want})"
                )
        elif m.group("v") != want:
            if write:
                tfvars = rx.sub(lambda mm, w=want: f'{mm.group("lead")}"{w}"', tfvars, count=1)
            else:
                problems.append(
                    f"{tfvars_path}: {role}_image is {m.group('v')}, release {version} is {want}"
                )
    if write:
        tfvars_path.write_text(tfvars)
    return problems


def run(
    repo: Path,
    manifest: dict,
    registry: dict,
    require_latest: bool,
    write: bool,
    grace_days: int = 14,
    today: datetime.date | None = None,
    candidate_ref: str | None = None,
) -> list[str]:
    today = today or datetime.date.today()
    roots = sorted(p.parent for p in repo.glob("deployments/*/install/main.tf"))
    if not roots:
        return [f"{repo}: no deployments/*/install/main.tf found"]
    problems: list[str] = []
    for root in roots:
        problems += check_root(
            root, manifest, registry, require_latest, write, grace_days, today, candidate_ref
        )
    return problems


def selftest() -> int:
    manifest = {
        "latest": "0.23.0",
        "releases": {
            "0.1.0": {"images": {"api": "r/api:v1", "frontend": "r/frontend:v1"}},
            "0.2.0": {"images": {"api": "r/api:v2", "frontend": "r/frontend:v2"}},
            "0.23.0": {"images": {"api": "r/api:v3", "frontend": "r/frontend:v3"}},
        },
    }
    d = datetime.date
    registry = {"0.1.0": d(2025, 12, 1), "0.2.0": d(2026, 1, 10)}
    with_23 = {**registry, "0.23.0": d(2026, 3, 1)}

    def case(version, api=None, fe=None, latest=True, write=False, today=d(2026, 2, 1), reg=None):
        root = Path(tempfile.mkdtemp())
        r = root / "deployments" / "prod" / "install"
        r.mkdir(parents=True)
        (r / "main.tf").write_text(
            f'module "masterly" {{\n  source  = "{SOURCE}"\n  version = "{version}"\n}}\n'
        )
        lines = "".join(
            f'{k}_image = "{v}"\n' for k, v in (("api", api), ("frontend", fe)) if v is not None
        )
        (r / "terraform.tfvars").write_text(lines)
        return run(root, manifest, reg or registry, latest, write, 14, today), root

    failures = []

    def expect(name: str, problems: list[str], ok: bool):
        if (not problems) != ok:
            failures.append(f"{name}: expected {'pass' if ok else 'fail'}, got {problems}")

    expect("current", case("0.2.0", "r/api:v2", "r/frontend:v2")[0], True)
    expect("stale past grace",
           case("0.1.0", "r/api:v1", "r/frontend:v1", today=d(2026, 1, 25))[0], False)
    expect("stale within grace",
           case("0.1.0", "r/api:v1", "r/frontend:v1", today=d(2026, 1, 20))[0], True)
    expect("stale allowed", case("0.1.0", "r/api:v1", "r/frontend:v1", latest=False)[0], True)
    expect("range", case("~> 0.2", "r/api:v2", "r/frontend:v2")[0], False)
    expect("in the manifest, not yet published", case("0.23.0")[0], False)
    expect("wrong image", case("0.2.0", "r/api:v1", "r/frontend:v2")[0], False)
    expect("no image lines before release_channel", case("0.2.0")[0], False)
    expect("no image lines from release_channel on",
           case("0.23.0", today=d(2026, 3, 2), reg=with_23)[0], True)
    expect("matching image lines from release_channel on",
           case("0.23.0", "r/api:v3", "r/frontend:v3", today=d(2026, 3, 2), reg=with_23)[0], True)
    expect("stale image lines from release_channel on",
           case("0.23.0", "r/api:v2", "r/frontend:v3", today=d(2026, 3, 2), reg=with_23)[0], False)
    def candidate(source_line: str, ref: str | None):
        root = Path(tempfile.mkdtemp())
        r = root / "deployments" / "prod" / "install"
        r.mkdir(parents=True)
        (r / "main.tf").write_text(f'module "masterly" {{\n  {source_line}\n}}\n')
        (r / "terraform.tfvars").write_text("")
        return run(root, manifest, registry, True, False, 14, d(2026, 2, 1), ref)

    git = 'source = "git::https://github.com/masterly-data/terraform-azurerm-masterly.git?ref=abc123"'
    expect("git source without candidate mode", candidate(git, None), False)
    expect("git source in candidate mode", candidate(git, "abc123"), True)
    expect("git source, another ref", candidate(git, "def456"), False)
    expect("registry source in candidate mode",
           candidate(f'source  = "{SOURCE}"\n  version = "0.2.0"', "abc123"), False)
    problems, root = case("0.2.0", "r/api:v1", "r/frontend:v1", write=True)
    expect("write", problems, True)
    expect("after write", run(root, manifest, registry, True, False, 14, d(2026, 2, 1)), True)

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", help="a local MANIFEST.json instead of the module's main branch")
    ap.add_argument("--registry", help="a local JSON {version: YYYY-MM-DD} instead of the registry")
    ap.add_argument("--require-latest", action="store_true")
    ap.add_argument("--grace-days", type=int, default=14)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    repo = Path(__file__).resolve().parent.parent
    candidate_ref = os.environ.get("CANDIDATE_REF") or None
    if candidate_ref:
        print(f"candidate mode: expecting the module at git ref {candidate_ref}")
        problems = run(repo, {}, {}, False, False, a.grace_days, None, candidate_ref)
    else:
        problems = run(
            repo, load_manifest(a.manifest), load_registry(a.registry), a.require_latest,
            a.write, a.grace_days,
        )
    for p in problems:
        print(p)
    print("OK" if not problems else f"FAIL: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
