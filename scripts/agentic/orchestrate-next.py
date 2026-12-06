#!/usr/bin/env python3
"""Print the orchestrator's next actions (docs/agentic/process.md,
sections 4.1 to 4.8).

    scripts/agentic/orchestrate-next.py [--running N] [--limit N] [--json]

--running is the number of implementers that run now (no script can see a
running agent). --limit is the most implementers at once (the `limit`
setting of .claude/agentic.json, 4.1).
The script prints one line for each action and starts nothing:

    start-implementer  #717 [WP-145]  implementer  sonnet  medium
    start-implementer  #720 [Mod-4]   test-author  opus    medium  (label test-wp)
    start-L1           PR #12         pr-reviewer  sonnet
    do-L2              PR #12         pr-reviewer-l2  opus
    mark-ready         PR #12         orchestrator -  (the reviews approve a draft)
    merge-gate         PR #12         orchestrator -
    fix-round          PR #12         implementer  sonnet  medium  (round 2)
    escalate           PR #12         orchestrator -
    relabel            #717           orchestrator -  (relabel to model:sonnet)
    needs-human        PR #12         developer    -
    freeze             #1001          orchestrator -  (audit merge freeze: ...)

A `freeze` line comes first while an audit holds the merge freeze (an open
issue with the label `audit:freeze`, docs/agentic/adversarial-review.md
step 0). `scripts/agentic/merge-gate.py` fails every PR then, so the script
prints no start-implementer line until the freeze closes. Reviews and fix
rounds of PRs that stay open go on.

Each PR gets one review agent for each round (section 4.3, 4.4). Without
`needs-L2` on the WP or the PR, L1 (`pr-reviewer`) reviews it: start-L1.
With the label, L2 (`pr-reviewer-l2`) reviews it, and does the L1 checks
too: do-L2, never start-L1. When the label arrives after an L1 review on
the head (an `L2 requested:` line, or the guard), do-L2 follows on the same
head, whatever L1 said. A PR whose latest L2 verdict reads changes gets a
new L2 after an L1 approve, with or without the label, because merge gate 3
fails on it.

On a changes verdict (section 4.5): an L1 changes leads to a fix round, up
to 3 rounds. An L2 changes leads to a fix round when the L2 comment marks
every blocking finding "needs decision: no". A finding marked "needs
decision: yes", a comment with no such mark, or a second L2 changes on the
PR (after a fix round) leads to escalate.

The order of ready WPs is: priority label, wave, number. The "critical path"
tie-break of section 4.1 is a judgment and stays with the orchestrator.

Needs python3 and an authenticated `gh`.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402
import scrum  # noqa: E402
from config import SETTINGS  # noqa: E402

DEFAULT_LIMIT = SETTINGS["limit"]
MAX_ROUNDS = 3  # section 4.5
TEST_AUTHOR_MODEL = "opus"  # the tests are the spec of an epic (section 8.2)
NEEDS_L2 = "needs-L2"  # section 3.2
# The L2 comment marks each blocking finding (.claude/agents/pr-reviewer-l2.md).
DECISION = re.compile(r"needs decision:\s*(yes|no)\b", re.I)


def model_of(labels):
    """The implementer model from the `model:` label. The `default_model`
    setting when none."""
    for m in scrum.MODELS:
        if f"model:{m}" in labels:
            return m
    return SETTINGS["default_model"]


def effort_of(labels):
    """The implementer effort from the `effort:` label. Medium when none."""
    for e in scrum.EFFORTS:
        if f"effort:{e}" in labels:
            return e
    return "medium"


def is_test_wp(row):
    """A test WP of a story-first epic (section 8.2): the label `test-wp`.
    The title does not decide. A title that holds the word "test" is not
    proof: `[Process-1] Epic branches, test gate, ...` is no test WP."""
    return scrum.TEST_WP[0] in row["labels"]


def ready_key(row):
    wave = next((int(l.split(":")[1]) for l in row["labels"]
                 if re.fullmatch(r"wave:\d+", l)), 99)
    return (row["priority"] or "p9", wave, row["number"])


def action(kind, ref, agent, model="-", note="", effort="-"):
    return {"action": kind, "ref": ref, "agent": agent, "model": model,
            "effort": effort, "note": note}


def start_actions(rows, running, limit):
    """Rule 1: ready WPs, in order, while running < limit."""
    free = max(0, limit - running)
    ready = sorted((r for r in rows
                    if r["state"] == "open" and r["kind"] == "wp"
                    and not r["icebox"] and r.get("wp_state") == "ready"),
                   key=ready_key)
    out = []
    for r in ready[:free]:
        tid = ghlib.title_id(r["title"]) or ""
        if is_test_wp(r):
            agent, model = "test-author", TEST_AUTHOR_MODEL
        else:
            agent, model = "implementer", model_of(r["labels"])
        out.append(action("start-implementer", f"#{r['number']} [{tid}]", agent, model,
                          effort=effort_of(r["labels"])))
    return out


def verdict_count(comments, layer, verdict=None):
    """How many review comments of `layer` (with `verdict`, when given)."""
    n = 0
    for c in comments:
        m = ghlib.MARKER.match(c.get("body") or "")
        if m and m.group(1) == layer and verdict in (None, m.group(2)):
            n += 1
    return n


def l2_needs_decision(body):
    """True unless the L2 comment marks every blocking finding "needs
    decision: no". No mark at all reads as yes: the developer decides."""
    marks = [m.lower() for m in DECISION.findall(body or "")]
    return not marks or "yes" in marks


def fresh(c, pushed_at):
    """True when the review comment `c` is on the current head."""
    return c is not None and c["created_at"] >= pushed_at


def pr_actions(pr, wp_row, comments, pushed_at, human_ok):
    """Rules 2 to 7 for one PR. `wp_row` is the WP row of the PR, or None."""
    ref = f"PR #{pr['number']}"
    labels = set(wp_row["labels"]) if wp_row else set()
    labels |= {l["name"] for l in pr.get("labels", [])}
    if "status:escalated" in labels:
        return []
    latest, _ = ghlib.verdicts(comments)
    l1, l2 = latest.get("L1"), latest.get("L2")
    if NEEDS_L2 in labels:
        # Section 4.4: one reviewer, L2. It also does the L1 checks. A label
        # that arrived after an L1 review on this head starts it there.
        if not fresh(l2, pushed_at):
            return [action("do-L2", ref, "pr-reviewer-l2", "opus")]
        review = l2
    else:
        if not fresh(l1, pushed_at):
            return [action("start-L1", ref, "pr-reviewer", "sonnet")]
        review = l1
        # A stale L2 changes still fails merge gate 3, so a new L2 must
        # replace it once L1 approves.
        if l1["verdict"] == "approve" and l2 is not None and l2["verdict"] == "changes":
            if l2["created_at"] < l1["created_at"]:
                return [action("do-L2", ref, "pr-reviewer-l2", "opus")]
            review = l2
    who = "L2" if review is l2 else "L1"
    if review["verdict"] == "approve":
        if pr.get("draft"):
            # CI runs only on a ready PR (section 4.11).
            return [action("mark-ready", ref, "orchestrator",
                           note="CI starts when the PR is ready")]
        if not human_ok:
            return [action("needs-human", ref, "developer",
                           note="waits for human-approved")]
        return [action("merge-gate", ref, "orchestrator")]
    # The verdict of the reviewing layer reads changes.
    if who == "L2":
        # Section 4.5: one fix round at once when no finding needs a
        # decision; else, and on a second L2 changes, the developer decides.
        if verdict_count(comments, "L2", "changes") >= 2:
            return [action("escalate", ref, "orchestrator",
                           note="second L2 changes after a fix round: the developer decides (4.5)")]
        if l2_needs_decision(l2.get("body")):
            return [action("escalate", ref, "orchestrator",
                           note="an L2 finding needs a decision (4.5)")]
    rounds = max(0, verdict_count(comments, who) - 1)
    if rounds >= MAX_ROUNDS:
        return [action("escalate", ref, "orchestrator",
                       note=f"{rounds} fix rounds without a pass (4.5)")]
    model = model_of(labels)
    out = []
    if "model:haiku" in labels and rounds >= 1:
        out.append(action("relabel", f"#{wp_row['number']}", "orchestrator",
                          note="relabel to model:sonnet (4.8)"))
        model = "sonnet"
    out.append(action("fix-round", ref, "implementer", model,
                      note=f"round {rounds + 1}, {who} says changes"
                      + (", no decision needed" if who == "L2" else ""),
                      effort=effort_of(labels)))
    return out


def freeze_actions(freezes):
    """One `freeze` line for each open audit merge freeze."""
    return [action("freeze", f"#{f['number']}", "orchestrator",
                   note="audit merge freeze: merge-gate fails every PR, "
                        "so no WP starts; the audit lead lifts it")
            for f in freezes]


def plan(rows, prs, pr_info, running, limit, freezes=()):
    """All actions. `pr_info` is {pr number: (comments, pushed_at, human_ok)}."""
    out = freeze_actions(freezes)
    for pr in prs:
        if pr["number"] not in pr_info:
            continue
        wp_row = next((r for r in rows if r["state"] == "open" and r["kind"] == "wp"
                       and r.get("pr") == pr["number"]), None)
        if pr.get("draft") and wp_row is None:
            continue    # A draft that is not a WP's PR is not ours to drive.
        comments, pushed, human_ok = pr_info[pr["number"]]
        out += pr_actions(pr, wp_row, comments, pushed, human_ok)
    if not freezes:
        out += start_actions(rows, running, limit)
    return out


def collect_pr(pr, row):
    """(comments, pushed_at, human_ok) from the network."""
    n = pr["number"]
    head = pr["head"]["sha"]
    comments = ghlib.pages(f"issues/{n}/comments")
    commits = ghlib.pages(f"pulls/{n}/commits")
    pushed = ghlib.pushed_at(head, commits[-1])
    labels = {l["name"] for l in pr["labels"]} | (set(row["labels"]) if row else set())
    approved = [r["user"]["login"] for r in ghlib.pages(f"pulls/{n}/reviews")
                if r["state"] == "APPROVED" and r["commit_id"] == head]
    latest, _ = ghlib.verdicts(comments)
    ok, _ = ghlib.gate_human(labels, approved, latest.get("L2"))
    return comments, pushed, ok


def format_line(a):
    line = f"{a['action']:<18} {a['ref']:<16} {a['agent']:<13} {a['model']}"
    if a["effort"] != "-":
        line += f"  {a['effort']}"
    return line + (f"  ({a['note']})" if a["note"] else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--running", type=int, default=0,
                    help="implementers that run now")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                    help=f"most implementers at once (default {DEFAULT_LIMIT})")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    issues = scrum.fetch_issues()
    rows = scrum.build(issues, scrum.fetch_links(issues))
    prs = scrum.fetch_open_prs()
    scrum.finish_flags(rows, prs)
    info = {}
    for pr in prs:
        row = next((r for r in rows if r["state"] == "open" and r["kind"] == "wp"
                    and r.get("pr") == pr["number"]), None)
        if pr.get("draft") and row is None:
            continue
        info[pr["number"]] = collect_pr(pr, row)
    actions = plan(rows, prs, info, args.running, args.limit,
                   ghlib.freezes_of(issues))
    if args.json:
        json.dump(actions, sys.stdout, indent=1)
        print()
    else:
        for a in actions:
            print(format_line(a))
        if not actions:
            print("nothing to do")


if __name__ == "__main__":
    main()
