#!/usr/bin/env python3
"""The mechanical steps after a merge (.claude/skills/qizzical/docs/process.md, 4.7).

    .claude/skills/qizzical/scripts/after-merge.py PR [--local-ci RESULT.json] [--dry-run]

Each step prints one line: `done`, `nothing`, or `failed`. A rerun repeats
nothing: a closed issue stays closed, a removed label stays removed, a PR is
listed in the ci:billing issue once, and the token report is posted once.
--dry-run prints the steps and writes nothing.

    1. close the WP issue, if the merge did not (a merge into a branch other
       than the default one), and remove its status:* labels, also when GitHub
       closed it. A coach PR (section 9.3) has none: `nothing`
    2. close the phase epic when its last sub-issue closed
    3. list the open PRs that now conflict with their base
    4. list the PR in the ci:billing issue (section 4.10), with the jobs
       that read not-run in --local-ci
    5. scrum.py snapshot --fix-status
    6. token-report.py wp --post: the tokens and fix rounds of the WP, as a
       comment on its issue (.claude/skills/qizzical/docs/tokens.md)

Out of scope: contract reconciliation (4.7, step 6).
Needs python3 and an authenticated `gh`.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402
import scrum  # noqa: E402
from records import TOKENS_MARKER, closing_lines  # noqa: E402

BILLING_LABEL = "ci:billing"
LIST_HEADING = "## Merged while CI was out of minutes"


def step(name, status, text):
    print(f"{name:<9} {status:<8} {text}")


class Gh:
    """The GitHub calls of this script. Tests replace it with a stub."""

    def get(self, path):
        """GET that returns None on a 404 (for example, an issue with no parent)."""
        return ghlib.api(path, missing_ok=True)

    def pages(self, path):
        return ghlib.pages(path)

    def write(self, path, method, body):
        return ghlib.api(path, method, body)


def close_issue(gh, dry, number, comment):
    """Close an issue as completed with one comment. Returns a status line."""
    if dry:
        return "done", f"would close #{number} as completed"
    gh.write(f"issues/{number}/comments", "POST", {"body": comment + scrum.FOOTER})
    gh.write(f"issues/{number}", "PATCH", {"state": "closed", "state_reason": "completed"})
    return "done", f"closed #{number} as completed"


def drop_status(gh, dry, issue, number):
    """Remove every status:* label of the issue. Returns a text for each."""
    out = []
    for name in [l["name"] for l in issue.get("labels", [])]:
        if not name.startswith("status:"):
            continue
        if dry:
            out.append(f"would remove {name} from #{number}")
            continue
        gh.write(f"issues/{number}/labels/{urllib.parse.quote(name, safe='')}", "DELETE", None)
        out.append(f"removed {name} from #{number}")
    return out


def step_wp_issue(gh, dry, pr, issues):
    if not issues:
        if ghlib.is_coach_pr(pr):
            return "nothing", "coach PR: it closes no issue"
        return "failed", "the PR body has no leading `Closes #N` line"
    out, done = [], False
    for n in issues:
        issue = gh.get(f"issues/{n}")
        if issue is None:
            out.append(f"#{n} not found")
            continue
        if issue["state"] == "closed":
            out.append(f"#{n} already closed")
        else:
            base = pr["base"]["ref"]
            msg = (f"Closed by hand: PR #{pr['number']} merged into `{base}`, "
                   "where GitHub does not act on `Closes`.")
            out.append(close_issue(gh, dry, n, msg)[1])
            done = True
        removed = drop_status(gh, dry, issue, n)
        out += removed
        done |= bool(removed)
    return ("done" if done else "nothing"), "; ".join(out)


def step_epic(gh, dry, issues):
    out, done = [], False
    for n in issues:
        parent = gh.get(f"issues/{n}/parent")
        if not parent:
            out.append(f"#{n} has no parent")
            continue
        p = parent["number"]
        if parent["state"] == "closed":
            out.append(f"#{p} already closed")
            continue
        subs = gh.pages(f"issues/{p}/sub_issues")
        left = [s["number"] for s in subs if s["state"] == "open"]
        if left:
            out.append(f"#{p} has {len(left)} open sub-issues")
            continue
        labels = [l["name"] for l in parent.get("labels", [])]
        if "epic" not in labels:
            out.append(f"#{p} is not an epic")
            continue
        out.append(close_issue(gh, dry, p, f"Closed: its last sub-issue (#{n}) closed.")[1])
        done = True
    return ("done" if done else "nothing"), "; ".join(out) or "no issue"


def step_conflicts(gh, pr_number):
    bad, unknown = [], []
    for p in gh.pages("pulls?state=open"):
        if p["number"] == pr_number or not ghlib.title_id(p["title"]):
            continue
        full = gh.get(f"pulls/{p['number']}")
        state = full.get("mergeable_state")
        if state == "dirty":
            bad.append(f"#{p['number']} ({p['base']['ref']})")
        elif full.get("mergeable") is None:
            unknown.append(f"#{p['number']}")
    if not bad and not unknown:
        return "nothing", "no open WP PR conflicts with its base"
    text = ("conflict: " + ", ".join(bad)) if bad else ""
    if unknown:
        text += ("; " if text else "") + "not computed yet: " + ", ".join(unknown)
    return "done", text


def billing_line(pr, local):
    sha = (pr.get("merge_commit_sha") or "")[:7]
    tid = ghlib.title_id(pr["title"])
    head = f"- #{pr['number']} (`{sha}`" + (f", {tid}" if tid else "") + ")"
    not_run = sorted(j for j, s in (local or {}).get("jobs", {}).items() if s == "not-run")
    tail = ": merged by the orchestrator."
    if not_run:
        tail += " Not run: " + ", ".join(f"`{j}`" for j in not_run) + "."
    return head + tail


def add_to_list(body, line):
    """Put `line` at the end of the list under LIST_HEADING."""
    lines = body.split("\n")
    try:
        i = lines.index(LIST_HEADING)
    except ValueError:
        return body.rstrip("\n") + f"\n\n{LIST_HEADING}\n\n{line}\n"
    end = len(lines)
    for j in range(i + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    while end > i + 1 and lines[end - 1].strip() in ("",):
        end -= 1
    lines.insert(end, line)
    return "\n".join(lines)


def step_billing(gh, dry, pr, local):
    found = [i for i in gh.pages(f"issues?state=open&labels={BILLING_LABEL}")
             if "pull_request" not in i]
    if not found:
        return "nothing", f"no open {BILLING_LABEL} issue"
    issue = found[0]
    body = issue.get("body") or ""
    if re.search(rf"^- #{pr['number']}\b", body, re.M):
        return "nothing", f"#{pr['number']} already listed in #{issue['number']}"
    if dry:
        return "done", f"would list #{pr['number']} in #{issue['number']}"
    gh.write(f"issues/{issue['number']}", "PATCH",
             {"body": add_to_list(body, billing_line(pr, local))})
    return "done", f"listed #{pr['number']} in #{issue['number']}"


def run_script(name, *args):
    proc = subprocess.run([sys.executable, "-B", os.path.join(HERE, name), *args],
                          capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def step_housekeeping(gh, dry, pr, issues, run=run_script):
    out, failed, done = [], False, False
    if dry:
        out.append("would run scrum.py snapshot --fix-status")
    else:
        rc, text = run("scrum.py", "snapshot", "--fix-status")
        failed |= rc != 0
        done = rc == 0
        out.append("snapshot ok" if rc == 0 else "snapshot failed: " + (text.splitlines() or [""])[-1])
    status = "failed" if failed else ("done" if done or dry else "nothing")
    return status, "; ".join(out)


def step_tokens(gh, dry, pr, issues, run=run_script):
    """Post the token report on the WP issue, once. Only a transcript on this
    machine can name the WP, so a run elsewhere finds none and posts nothing."""
    if not issues:
        return "nothing", "no WP issue"
    n = issues[0]
    if any((c.get("body") or "").startswith(TOKENS_MARKER)
           for c in gh.pages(f"issues/{n}/comments")):
        return "nothing", f"token report already on #{n}"
    if dry:
        return "done", f"would post the token report on #{n}"
    rc, text = run("token-report.py", "wp", "--issue", str(n), "--pr", str(pr["number"]), "--post")
    last = (text.splitlines() or [""])[-1]
    if rc != 0:
        return "failed", f"token report failed: {last}"
    if "no transcript names" in text:
        return "nothing", f"no transcript on this machine names #{n}"
    return "done", f"token report posted on #{n}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr", type=int)
    ap.add_argument("--local-ci", help="RESULT.json of local-ci.py (the file that merge-gate.py read)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    gh = Gh()
    pr = gh.get(f"pulls/{args.pr}")
    if pr is None or not pr.get("merged"):
        sys.exit(f"PR #{args.pr} is not merged")
    local = None
    if args.local_ci:
        with open(args.local_ci) as f:
            local = json.load(f)
    issues = closing_lines(pr.get("body"))
    step("wp-issue", *step_wp_issue(gh, args.dry_run, pr, issues))
    step("epic", *step_epic(gh, args.dry_run, issues))
    step("conflicts", *step_conflicts(gh, args.pr))
    step("billing", *step_billing(gh, args.dry_run, pr, local))
    step("snapshot", *step_housekeeping(gh, args.dry_run, pr, issues))
    step("tokens", *step_tokens(gh, args.dry_run, pr, issues))


if __name__ == "__main__":
    main()
