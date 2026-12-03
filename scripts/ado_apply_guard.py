#!/usr/bin/env python3
"""Azure Pipelines: refuse to apply a commit that no completed pull request created.

The apply pipeline's equivalent of the GitHub apply job's guard (docs/azure-devops.md, step 8). A
commit on main that no pull request created had no plan reviewed, so the apply stops before
it signs in to Azure or runs Terraform.

  ado_apply_guard.py --branch refs/heads/main

It passes only when both hold:

  1. The run is on that branch (BUILD_SOURCEBRANCH).
  2. Azure Repos names a completed pull request into that branch whose merge commit is the
     commit being applied (BUILD_SOURCEVERSION). It asks the pull request query API for
     `lastMergeCommit`, the commit a pull request created when it completed.

The second holds for a pull request completed with "Merge (no fast forward)" or "Squash commit".
"Rebase and fast-forward" puts the source commits on main and creates no merge commit, so it
fails here, and the changed-file selection (scripts/ado_installs.py) would see only the last of
those commits as well. Limit main's branch policy to the first two merge types.

Unlike the GitHub guard, this runs on manual runs too: a manual apply of main applies main's
newest commit, which must itself have come through a pull request.

It is a guard, not a permission: branch policies on main, and branch control on the apply
service connection and Environment, are what stop a direct push. The guard raises the bar for
the case where those are missing or bypassed.

Reads SYSTEM_COLLECTIONURI, SYSTEM_TEAMPROJECTID, BUILD_REPOSITORY_ID, BUILD_SOURCEBRANCH,
BUILD_SOURCEVERSION and SYSTEM_ACCESSTOKEN (mapped explicitly in the pipeline). The build
service needs Read on the repository, which it has by default.

Standard library only.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def pull_requests_for(response: dict, commit: str) -> list[dict]:
    """Every pull request the query response names for this commit."""
    found: list[dict] = []
    for result in response.get("results") or []:
        if not isinstance(result, dict):
            continue
        for sha, prs in result.items():
            if sha.lower() == commit.lower() and isinstance(prs, list):
                found.extend(p for p in prs if isinstance(p, dict))
    return found


def verdict(branch: str, source_branch: str, commit: str, response: dict | None) -> str | None:
    """None when the apply may go ahead, otherwise the reason it may not."""
    if source_branch != branch:
        return (
            f"this run is on {source_branch or 'no branch'}, not {branch}. Apply runs only on "
            f"{branch}, after a pull request into it has been reviewed and completed"
        )
    if response is None:
        return "the pull request query returned nothing"
    completed = [
        p for p in pull_requests_for(response, commit)
        if str(p.get("status", "")).lower() == "completed" and p.get("targetRefName") == branch
    ]
    if not completed:
        seen = ", ".join(
            f"#{p.get('pullRequestId')} ({p.get('status')}, into {p.get('targetRefName')})"
            for p in pull_requests_for(response, commit)
        )
        return (
            f"commit {commit} was not created by a completed pull request into {branch}, so no "
            f"plan was reviewed (pull requests found for it: {seen or 'none'}). If it came from "
            f"a pull request completed with 'Rebase and fast-forward', limit {branch}'s branch "
            f"policy to 'Merge (no fast forward)' and 'Squash commit' (docs/azure-devops.md, step 8)"
        )
    return None


def query(commit: str) -> dict:
    base = os.environ["SYSTEM_COLLECTIONURI"].rstrip("/")
    project = os.environ["SYSTEM_TEAMPROJECTID"]
    repo = os.environ["BUILD_REPOSITORY_ID"]
    token = os.environ.get("SYSTEM_ACCESSTOKEN", "")
    if not token or token.startswith("$("):
        raise RuntimeError("SYSTEM_ACCESSTOKEN is not mapped into this step")
    url = f"{base}/{project}/_apis/git/repositories/{repo}/pullrequestquery?api-version=7.1"
    body = json.dumps({"queries": [{"type": "lastMergeCommit", "items": [commit]}]}).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - the organization's own URL
        return json.loads(r.read())


def selftest() -> int:
    failures: list[str] = []
    main_ref = "refs/heads/main"
    sha = "a" * 40

    def expect(name, got_reason, ok):
        if (got_reason is None) != ok:
            failures.append(f"{name}: expected {'pass' if ok else 'fail'}, got {got_reason!r}")

    def response(prs):
        return {"queries": [{"type": "lastMergeCommit", "items": [sha]}], "results": [{sha: prs}]}

    done = {"pullRequestId": 7, "status": "completed", "targetRefName": main_ref}
    expect("merged pull request", verdict(main_ref, main_ref, sha, response([done])), True)
    expect("upper-case sha in the response",
           verdict(main_ref, main_ref, sha, {"results": [{sha.upper(): [done]}]}), True)
    expect("no pull request", verdict(main_ref, main_ref, sha, response([])), False)
    expect("empty results", verdict(main_ref, main_ref, sha, {"results": []}), False)
    expect("no response", verdict(main_ref, main_ref, sha, None), False)
    expect("active, not completed",
           verdict(main_ref, main_ref, sha, response([{**done, "status": "active"}])), False)
    expect("into another branch",
           verdict(main_ref, main_ref, sha, response([{**done, "targetRefName": "refs/heads/dev"}])),
           False)
    expect("run on another branch", verdict(main_ref, "refs/heads/feature", sha, response([done])),
           False)
    expect("another commit's pull request",
           verdict(main_ref, main_ref, sha, {"results": [{"b" * 40: [done]}]}), False)

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    if len(sys.argv) != 3 or sys.argv[1] != "--branch":
        print("usage: ado_apply_guard.py --branch refs/heads/main")
        return 2
    branch = sys.argv[2]
    source_branch = os.environ.get("BUILD_SOURCEBRANCH", "")
    commit = os.environ.get("BUILD_SOURCEVERSION", "")
    response = None
    if source_branch == branch:
        try:
            response = query(commit)
        except (urllib.error.URLError, RuntimeError, KeyError, ValueError) as e:
            print(f"##vso[task.logissue type=error]could not ask Azure Repos which pull request "
                  f"created {commit}: {e}")
            return 1
    reason = verdict(branch, source_branch, commit, response)
    if reason:
        print(f"##vso[task.logissue type=error]{reason}")
        return 1
    prs = [p.get("pullRequestId") for p in pull_requests_for(response or {}, commit)]
    print(f"OK: {commit} was created by pull request {', '.join(map(str, prs))} into {branch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
