#!/usr/bin/env python3
"""Merge gate for the orchestrator (.claude/skills/qizzical/docs/process.md, section 4.6).

    .claude/skills/qizzical/scripts/merge-gate.py PR [--local-ci RESULT.json] [--merge] [--json]

Checks the six gates on the current head commit of the pull request, and
prints one line for each gate:

    0. The PR is not a draft (CI starts when a PR is ready, section 4.11).
    1. CI is green, or the PR is docs-only, or CI is out of minutes (4.10) and
       the local run in RESULT.json passed on this head and this base.
       When every red check also fails on the base branch's head, gate 1
       still fails and says "CI already broken on main: <check>": no code
       change of the PR fixes it, so the developer decides (not a fix round).
       When `protected-paths` failed before the last scope grant, gate 1
       says so, with the time and the command that re-runs the job.
    2. Without `needs-L2` on the PR or its issue: the latest L1 verdict
       reads approve, and no push came after it (an orchestrator merge
       commit that resolves only the `deps_files` keeps it, section 3.4).
       With the label, L2 is the one reviewer (section 4.4), and the gate
       passes with the note "needs-L2: L2 reviews". A latest L1 changes
       still fails it, unless an L2 verdict came after it (L2 triaged it).
    3. With `needs-L2`: the latest L2 verdict reads approve, and no push
       came after it. Without the label the gate passes with the note
       "no needs-L2". A latest L2 verdict of changes fails it with or
       without the label (section 4.6).
    4. A needs-human PR or issue has human approval (an APPROVED review, the
       label human-approved, or a delegate approve on the head). A `contract`
       PR needs it too, unless the latest L2 approve marker reads
       `contract=additive` (section 6.3).
    5. GitHub reports no merge conflict.
    6. No audit merge freeze stays open: no open issue has the label
       `audit:freeze` (.claude/skills/qizzical/docs/adversarial-review.md, step 0). The gate
       names the issue. The audit lead closes it with `audit.py freeze close
       NAME`, or the developer closes the issue. If the gate cannot read
       the issues, it exits with an error and merges nothing.
    A developer overrule (`qizzical decide PR overrule`, a decision claim
    with `result=overrule` on the head, after the latest verdict) passes
    gates 2 and 3, and names the overrule. It stands after a fix round with
    no commit (ghlib.standing_overrule).

    A coach PR (ghlib.is_coach_pr) gets no review (section 9.3). Gates 2 and 3
    pass on the developer's approval (an APPROVED review or the label
    human-approved) and fail without it. Verdicts, an overrule and a delegate
    approve do not count there. The other gates apply as for any PR.

It also fails when a review marker was escaped (`&lt;!--` in place of
`<!--`). An escaped marker is not a verdict.

The exit code is 0 when every gate passes and 1 when one fails. With
--merge, a pass is followed by a squash merge that pins the full head SHA. A
PR from an `epic/*` branch into main is refused: the developer merges it by
rebase (section 8.6).

When the merge call fails, or its answer is empty or not JSON, GitHub may
have merged all the same. The script reads the PR once more. Merged at the
reviewed head SHA: it prints the merge and exits 0. In every other case it
exits non-zero and says which: not merged (with the error of the merge call),
merged at another head SHA, or merge state unknown (the read failed too). It
does not retry the merge call.

RESULT.json is the file of a local CI run, for when GitHub Actions cannot
run (section 4.10). .claude/skills/qizzical/scripts/local-ci.py <PR> --out RESULT.json writes
it; any script that writes this shape works:

    {"head": "<full sha>", "base": "<full sha>", "ok": true,
     "jobs": {"test": "pass", "web": "base-red", "docker": "not-run"}}

"not-run" is a job this machine cannot run, and "base-red" a test that
fails on the base alone. Both pass, and the gate names them for the L2
comment.

Needs python3, git, and an authenticated `gh`.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
from ghlib import GREEN, ci_state, gate_human, is_docs_only, pushed_at, verdicts  # noqa: E402
from config import SETTINGS  # noqa: E402

DEPS_FILES = set(SETTINGS["deps_files"])
NEEDS_L2 = "needs-L2"  # .claude/skills/qizzical/docs/process.md section 3.2


def gate_ci(files, ci, local, head, base_sha):
    state, detail = ci
    if state == "green":
        return True, detail
    if is_docs_only(files):
        return True, "docs-only PR, no CI needed (section 4.6)"
    if state != "out-of-minutes":
        return False, detail
    if local is None:
        return False, ("CI is out of minutes; run .claude/skills/qizzical/scripts/local-ci.py <PR> --out RESULT.json "
                       "and pass --local-ci")
    if local.get("head") != head:
        return False, f"local CI ran on {str(local.get('head'))[:12]}, head is {head[:12]}"
    if local.get("base") != base_sha:
        return False, (f"local CI ran on base {str(local.get('base'))[:12]}, "
                       f"base is now {base_sha[:12]}; run it again")
    if not local.get("ok"):
        bad = [j for j, s in local.get("jobs", {}).items() if s == "fail"]
        return False, "local CI failed: " + (", ".join(bad) or "see the result file")
    notes = []
    for status in ("not-run", "base-red"):
        jobs = [j for j, s in local.get("jobs", {}).items() if s == status]
        if jobs:
            notes.append(f"{status}: {', '.join(jobs)}")
    return True, "out of minutes; local CI passed" + (f" ({'; '.join(notes)})" if notes else "")


def gate_verdict(layer, latest, pushed_at, kept=False):
    c = latest.get(layer)
    if c is None:
        return False, f"no {layer} verdict"
    if c["created_at"] < pushed_at and not kept:
        return False, f"{layer} verdict ({c['created_at']}) is older than the head push ({pushed_at})"
    if c["verdict"] != "approve":
        return False, f"latest {layer} verdict is {c['verdict']}"
    note = " (kept across a merge that changed only deps files)" if c["created_at"] < pushed_at else ""
    return True, f"{layer} approve at {c['created_at']}{note}"


def gate_l1(latest, pushed_at, labels, kept=False):
    """Gate 2. With needs-L2, L2 reviews alone (section 4.4). A latest L1
    changes fails, unless a later L2 verdict triaged it."""
    if NEEDS_L2 not in labels:
        return gate_verdict("L1", latest, pushed_at, kept)
    c, l2 = latest.get("L1"), latest.get("L2")
    if c is not None and c["verdict"] == "changes" and (
            l2 is None or l2["created_at"] < c["created_at"]):
        return False, "latest L1 verdict is changes, and no L2 verdict came after it"
    return True, "needs-L2: L2 reviews"


def gate_l2(latest, pushed_at, labels):
    """Gate 3. L2 runs only on a WP with needs-L2 (section 4.4). A latest
    L2 verdict of changes fails with or without the label."""
    c = latest.get("L2")
    if c is not None and c["verdict"] == "changes":
        return False, "latest L2 verdict is changes"
    if NEEDS_L2 not in labels:
        return True, "no needs-L2"
    return gate_verdict("L2", latest, pushed_at)


def gate_coach(approval):
    """Gates 2 and 3 of a coach PR. `approval` is ghlib.developer_approval()."""
    if approval:
        return True, "coach PR: not reviewed, developer approved"
    return False, "coach PR: not reviewed; the developer merges it, and has not approved it"


def gate_conflict(mergeable, state):
    if mergeable is False or state == "dirty":
        return False, "merge conflict"
    if mergeable is None:
        return False, "GitHub has not computed mergeability yet; run again"
    return True, f"mergeable ({state})"


def gate_freeze(freezes):
    """Gate 6. No PR merges while an audit holds the merge freeze."""
    if not freezes:
        return True, "no audit merge freeze"
    names = ", ".join(f"#{f['number']}" for f in freezes)
    return False, (f"audit merge freeze open: {names} ({freezes[0]['title']}); "
                   "the audit lead closes it after triage (audit.py freeze "
                   "close NAME), or the developer closes the issue")


def evaluate(pr, files, comments, ci, labels, approved, local, base_sha,
             pushed_at, l1_kept=False, freezes=()):
    """The gate results as a list of (name, ok, reason)."""
    latest, escaped = verdicts(comments)
    head = pr["head"]["sha"]
    over = ghlib.standing_overrule(comments, head)
    why = f"overruled by the developer at {over['created_at']}" if over else ""
    if ghlib.is_coach_pr(pr):
        l1 = l2 = gate_coach(ghlib.developer_approval(labels, approved))
    elif over:
        l1 = l2 = (True, why)
    else:
        l1 = gate_l1(latest, pushed_at, labels, l1_kept)
        l2 = gate_l2(latest, pushed_at, labels)
    out = [
        ("1 CI", *gate_ci(files, ci, local, head, base_sha)),
        ("2 L1", *l1),
        ("3 L2", *l2),
        ("4 human", *gate_human(labels, approved, latest.get("L2"), latest.get("D"), pushed_at)),
        ("5 conflict", *gate_conflict(pr.get("mergeable"), pr.get("mergeable_state"))),
        ("6 freeze", *gate_freeze(freezes)),
    ]
    if pr.get("state", "open") != "open":
        out.insert(0, ("0 open", False, f"the PR is {pr['state']}"))
    if pr.get("draft"):
        # CI runs on ready_for_review (section 4.11), so a draft has no CI.
        out.insert(0, ("0 draft", False, "the PR is a draft; mark it ready so CI runs"))
    if escaped:
        out.append(("markers", False, "escaped review marker in " + ", ".join(escaped)))
    return out


def merge_keeps_l1(shas):
    """Section 3.4: True when every commit is a merge commit whose own
    resolution touched only the `deps_files` setting. A file that the merge
    resolved by hand differs from both parents."""
    if not shas:
        return False
    for sha in shas:
        parents = ghlib.git("rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]
        if len(parents) != 2:
            return False
        one = set(ghlib.git("diff", "--name-only", parents[0], sha).stdout.split())
        two = set(ghlib.git("diff", "--name-only", parents[1], sha).stdout.split())
        if not (one & two) <= DEPS_FILES:
            return False
    return True


def fetch_pr(n):
    pr = ghlib.api(f"pulls/{n}")
    for _ in range(3):
        if pr.get("mergeable") is not None:
            break
        time.sleep(3)
        pr = ghlib.api(f"pulls/{n}")
    return pr


def collect(n, local_path):
    pr = fetch_pr(n)
    head = pr["head"]["sha"]
    files = [f["filename"] for f in ghlib.pages(f"pulls/{n}/files")]
    comments = ghlib.pages(f"issues/{n}/comments")
    issues = ghlib.closing_lines(pr["body"])
    ci = ghlib.ci_of(head, pr["base"]["ref"], issues)
    labels = {l["name"] for l in pr["labels"]}
    for i in issues:
        labels |= {l["name"] for l in ghlib.api(f"issues/{i}")["labels"]}
    reviews = ghlib.pages(f"pulls/{n}/reviews")
    approved = [r["user"]["login"] for r in reviews
                if r["state"] == "APPROVED" and r["commit_id"] == head]
    local = None
    if local_path:
        with open(local_path) as f:
            local = json.load(f)
    commits = ghlib.pages(f"pulls/{n}/commits")
    when = pushed_at(head, commits[-1])
    base_sha = ghlib.api(f"branches/{pr['base']['ref']}")["commit"]["sha"]

    l1_kept = False
    latest, _ = verdicts(comments)
    if "L1" in latest and latest["L1"]["created_at"] < when:
        after = [c["sha"] for c in commits
                 if c["commit"]["committer"]["date"] > latest["L1"]["created_at"]]
        try:
            ghlib.git("fetch", "-q", "origin", f"pull/{n}/head")
            l1_kept = merge_keeps_l1(after)
        except subprocess.CalledProcessError:
            l1_kept = False
    return pr, evaluate(pr, files, comments, ci, labels,
                        approved, local, base_sha, when, l1_kept,
                        ghlib.open_freezes())


def merge_after_error(n, head, error):
    """The merge call of PR `n` failed with `error`. Return the merge commit
    SHA when GitHub merged it at `head` all the same; else exit non-zero."""
    try:
        now = ghlib.api(f"pulls/{n}")
        merged, at = now["merged"], now["head"]["sha"]
    except (SystemExit, ValueError, TypeError, KeyError) as e:
        sys.exit(f"merge state of #{n} unknown: the merge call failed ({error}), "
                 f"and the read of the PR failed too ({e}). Check the PR on GitHub.")
    if not merged:
        sys.exit(f"#{n} is not merged: {error}")
    if at != head:
        sys.exit(f"#{n} is merged at head {at}, not at the reviewed head {head}. "
                 f"The merge call failed: {error}")
    print(f"the merge call failed ({error}), but #{n} is merged at the reviewed head")
    return now.get("merge_commit_sha") or "?"


def merge(pr):
    if pr["base"]["ref"] == "main" and pr["head"]["ref"].startswith("epic/"):
        sys.exit("refused: an epic branch merges into main by the developer's rebase (section 8.6)")
    n = pr["number"]
    head = pr["head"]["sha"]
    try:
        res = ghlib.api(f"pulls/{n}/merge", "PUT", {
            "merge_method": "squash",
            "sha": head,
            "commit_title": f"{pr['title']} (#{n})",
        })
        if not res:
            raise ValueError("the merge call gave an empty answer")
        sha = res.get("sha", "?")
    except (SystemExit, ValueError) as e:  # gh failed, or its answer is unreadable
        sha = merge_after_error(n, head, e)
    print(f"merged #{n}: {sha}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr", type=int)
    ap.add_argument("--local-ci", metavar="RESULT.json")
    ap.add_argument("--merge", action="store_true",
                    help="squash-merge with the full head SHA when every gate passes")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    pr, results = collect(args.pr, args.local_ci)
    ok = all(r[1] for r in results)
    if args.json:
        json.dump({"pr": args.pr, "head": pr["head"]["sha"], "pass": ok,
                   "gates": [{"gate": g, "ok": o, "reason": r} for g, o, r in results]},
                  sys.stdout, indent=1)
        print()
    else:
        print(f"merge gate for #{args.pr} at {pr['head']['sha']}")
        for g, o, r in results:
            print(f"  {'pass' if o else 'FAIL'}  {g}: {r}")
        print("merge-gate: " + ("PASS" if ok else "FAIL"))
    if ok and args.merge:
        merge(pr)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
