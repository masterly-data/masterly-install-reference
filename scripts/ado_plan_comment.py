#!/usr/bin/env python3
"""Azure Pipelines: put a Terraform plan in front of the pull request's reviewers.

The plan pipeline's equivalent of the GitHub workflow's plan comment. Whoever approves the pull
request sees what merging it does, without opening the pipeline log.

  ado_plan_comment.py <title> <plan.txt>

It always attaches the plan to the run as a summary (the run's "Extensions" tab), which the pull
request's build validation links to. On a pull request build (BUILD_REASON = PullRequest) it
also tries to post the plan as a pull request comment, in a thread marked closed, so that a
"Check for comment resolution" branch policy does not wait on it.

Posting is opt-in. It needs "Contribute to pull requests" for the project's build service, which
the build service does not have by default, and which also lets it vote unless the repository's
Strict Vote Mode is on: since every pull request's plan run carries the build service's token,
granting it without Strict Vote Mode lets a pull request's plan approve pull requests. README.md,
"Azure DevOps", steps 6 and 8, say when it is acceptable. Refused for lack of that permission,
the script says so in one line and the run passes.

A comment holds at most 150,000 characters; the plan is cut to its last 60,000 characters,
like the GitHub comment, and says so.

Reads SYSTEM_COLLECTIONURI, SYSTEM_TEAMPROJECTID, BUILD_REPOSITORY_ID,
SYSTEM_PULLREQUEST_PULLREQUESTID, BUILD_REASON, AGENT_TEMPDIRECTORY and SYSTEM_ACCESSTOKEN.

Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

LIMIT = 60000
SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")


def body(title: str, plan: str) -> str:
    if len(plan) > LIMIT:
        plan = plan[-LIMIT:] + "\n\n[truncated: the full plan is in the pipeline log]"
    # A fence longer than any run of backticks in the plan, so the plan cannot close it.
    longest = max((len(m) for m in re.findall(r"`+", plan)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"#### Terraform plan: `{title}`\n\n{fence}terraform\n{plan}\n{fence}\n"


def post_thread(content: str) -> None:
    base = os.environ["SYSTEM_COLLECTIONURI"].rstrip("/")
    project = os.environ["SYSTEM_TEAMPROJECTID"]
    repo = os.environ["BUILD_REPOSITORY_ID"]
    pr = os.environ["SYSTEM_PULLREQUEST_PULLREQUESTID"]
    token = os.environ.get("SYSTEM_ACCESSTOKEN", "")
    if not token or token.startswith("$("):
        raise RuntimeError("SYSTEM_ACCESSTOKEN is not mapped into this step")
    url = (
        f"{base}/{project}/_apis/git/repositories/{repo}/pullRequests/{pr}/threads"
        f"?api-version=7.1"
    )
    payload = {
        "comments": [{"parentCommentId": 0, "content": content, "commentType": "text"}],
        "status": "closed",
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30):  # noqa: S310 - the organization's own URL
        pass


def selftest() -> int:
    failures: list[str] = []

    def expect(name, ok):
        if not ok:
            failures.append(name)

    short = body("prod/install", "No changes.")
    expect("short plan kept whole", "No changes." in short and "truncated" not in short)
    expect("title shown", "`prod/install`" in short)
    long = body("prod/install", "x" * (LIMIT + 10) + "TAIL")
    expect("long plan keeps its tail", long.rstrip().endswith("```") and "TAIL" in long)
    expect("long plan says it was cut", "truncated" in long)
    expect("long plan is bounded", len(long) < LIMIT + 500)
    fenced = body("prod/network", "a ```` b")
    expect("plan cannot close the fence", "`````terraform" in fenced)

    for f in failures:
        print(f"SELFTEST FAIL: {f}")
    print("selftest:", "FAIL" if failures else "OK")
    return 1 if failures else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    if len(sys.argv) != 3:
        print("usage: ado_plan_comment.py <title> <plan.txt>")
        return 2
    title, plan_path = sys.argv[1], Path(sys.argv[2])
    content = body(title, plan_path.read_text(errors="replace"))

    summary_dir = Path(os.environ.get("AGENT_TEMPDIRECTORY") or tempfile.mkdtemp())
    summary = summary_dir / f"plan-{SAFE_NAME.sub('-', title)}.md"
    summary.write_text(content)
    print(f"##vso[task.uploadsummary]{summary}")

    if os.environ.get("BUILD_REASON") != "PullRequest":
        print("Not a pull request build: the plan is on the run's summary only.")
        return 0
    try:
        post_thread(content)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            # The default: the build service may not comment. Not a fault, so not a warning.
            print("The plan is on this run's summary. Commenting it on the pull request is off "
                  "(README.md, 'Azure DevOps', step 6).")
            return 0
        print(f"##vso[task.logissue type=warning]could not comment the plan on the pull request "
              f"(HTTP {e.code}); it is on this run's summary.")
        return 0
    except (urllib.error.URLError, RuntimeError, KeyError) as e:
        print(f"##vso[task.logissue type=warning]could not comment the plan on the pull request "
              f"({e}); it is on this run's summary.")
        return 0
    print("Commented the plan on the pull request.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
