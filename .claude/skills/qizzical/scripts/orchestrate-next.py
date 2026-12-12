#!/usr/bin/env python3
"""Print the orchestrator's next actions (.claude/skills/qizzical/docs/process.md,
sections 4.1 to 4.8).

    .claude/skills/qizzical/scripts/orchestrate-next.py [--limit N] [--json | --brief]

--limit is the most implementers at once (the `limit` setting of
.qizzical/agentic.json, 4.1). The script counts the running implementers
itself: WPs with `status:in-progress` and no PR, and live `fix` claims.
--running N overrides that count.

The script prints one line for each action and starts nothing. Each action
that starts an agent carries a `claim` command: run
`qizzical <claim>` first, then start the agent. The claim (the label
`status:in-progress`, or a `<!-- claim:... -->` PR comment) tells the next
call that the work runs, so it never starts the same work twice. While a
claim lives, the PR gets a `wait` line. A claim ends with its result (a
verdict, a push, the developer's answer), or after ghlib.CLAIM_HOURS. When an
agent stops with no result, run `qizzical claim release REF`.

    start-implementer  #717 [WP-145]  implementer  sonnet  medium
    start-implementer  #720 [Mod-4]   test-author  opus    medium  (label test-wp)
    start-L1           PR #12         pr-reviewer  sonnet
    do-L2              PR #12         pr-reviewer  opus
    do-delegate        PR #12         delegate-reviewer opus  (needs-human, the reviews approve)
    mark-ready         PR #12         orchestrator -  (the reviews approve a draft)
    merge-gate         PR #12         orchestrator -
    fix-round          PR #12         implementer  sonnet  medium  (round 2)
    fix-round          PR #12         implementer  sonnet  medium  (CI is red: ...)
    needs-human        PR #12         developer    -       (CI already broken on main: <check>)
    escalate           PR #12         developer    -
    wait               PR #12         -            -  (a reviewer runs / CI runs)
    needs-human        PR #12         developer    -  (an escalation waits for an answer)
    freeze             #1001          orchestrator -  (audit merge freeze: ...)

A `freeze` line comes first while an audit holds the merge freeze (an open
issue with the label `audit:freeze`, .claude/skills/qizzical/docs/adversarial-review.md
step 0). `.claude/skills/qizzical/scripts/merge-gate.py` fails every PR then, so the script
prints no start-implementer line until the freeze closes. Reviews and fix
rounds of PRs that stay open go on.

Red CI on an approved ready PR gives a fix round, unless every red check
also has a non-green conclusion on the base branch's head: no code change
can fix that. Then `next` prints `needs-human` with "CI already broken on
main: <check>" and no fix-round. With one more red check of its own, the
fix-round names only the checks that the PR broke.

Each PR gets one review agent for each round (section 4.3, 4.4). Without
`needs-L2` on the WP or the PR, L1 (`pr-reviewer`) reviews it: start-L1.
With the label, L2 (`pr-reviewer` on opus) reviews it, and does the L1 checks
too: do-L2, never start-L1. When the label arrives after an L1 review on
the head (an `L2 requested:` line, or the guard), do-L2 follows on the same
head, whatever L1 said. A PR whose latest L2 verdict reads changes gets a
new L2 after an L1 approve, with or without the label, because merge gate 3
fails on it.

On a changes verdict (section 4.5): an L1 changes leads to a fix round, up
to 3 rounds. An L2 changes leads to a fix round when the L2 comment marks
every blocking finding "needs decision: no". A finding marked "needs
decision: yes", a comment with no such mark, or a second L2 changes on the
PR (after a fix round) leads to escalate: the developer decides. Its claim
(`claim decision PR`) records that the question is open; `next` then prints
`needs-human` for the PR until the developer answers with
`qizzical decide PR fix|overrule`. `fix` gives the fix round; `overrule`
treats the review as approved (merge gates 2 and 3 pass on it). A `model:haiku` WP after its first round gets its fix round on
sonnet, and the claim relabels it (4.8).

A `needs-human` PR (or a contract change that L2 did not class additive)
gets one more review after the reviewer approves and the PR is ready: the
delegate (`delegate-reviewer`, opus), the developer's stand-in. Its approve
on the head passes merge gate 4. Its `changes` gives a fix round, and the
PR goes through the reviewer and the delegate again. Its `escalate`, or a
second `changes`, escalates to the developer, as above.

An approved, ready PR is merged only on green CI. Red CI gives a fix round
with the failing checks; pending CI gives `wait`.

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
# The L2 comment marks each blocking finding (.claude/agents/pr-reviewer.md, Layer 2).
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


def action(kind, ref, agent, model="-", note="", effort="-", claim=None, prompt=None):
    return {"action": kind, "ref": ref, "agent": agent, "model": model,
            "effort": effort, "note": note, "claim": claim, "prompt": prompt}


def wait(ref, note):
    return action("wait", ref, "-", note=note)


def dispatch(a):
    """The action with the exact call that runs it: `prompt` (the whole prompt of the
    agent), `isolation` ("worktree" or None), and `claim` (the qizzical command
    to run before the agent starts)."""
    ref = a["ref"]
    num = re.search(r"(?:PR )?#(\d+)", ref)
    n = num.group(1) if num else ""
    d = dict(a, prompt=None, isolation=None)
    d.setdefault("claim", None)
    if a["action"] == "start-implementer":
        wp = re.search(r"\[([^\]]+)\]", ref)
        d["prompt"] = f"{wp.group(1) if wp else ''}, issue #{n}."
        d["isolation"] = "worktree"
    elif a["action"] == "start-L1":
        d["prompt"] = f"Review PR #{n}."
    elif a["action"] == "do-L2":
        d["prompt"] = f"L2 review PR #{n}."
    elif a["action"] == "do-delegate":
        d["prompt"] = f"Delegate review PR #{n}."
    elif a["action"] == "fix-round":
        d["prompt"] = a.get("prompt") or \
            f"Fix round on PR #{n}. The findings are in the latest review comment."
        d["isolation"] = "worktree"
    return d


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
                          effort=effort_of(r["labels"]), claim=f"claim start {r['number']}"))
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


def hours_between(a, b):
    from datetime import datetime
    f = "%Y-%m-%dT%H:%M:%SZ"
    return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds() / 3600


def live_claim(comments, head, now, last_verdict):
    """The claim that still holds on `head`, or None. A verdict after a
    claim ends it. A claim with no result ends after ghlib.CLAIM_HOURS."""
    c = ghlib.latest_claim(comments, head)
    if c is None or (last_verdict and c["created_at"] < last_verdict):
        return None
    if c["kind"] != "decision" and now and hours_between(c["created_at"], now) > ghlib.CLAIM_HOURS:
        return None
    return c


def pr_actions(pr, wp_row, comments, pushed_at, human_ok, head=None, ci=None, now=None):
    """Rules 2 to 7 for one PR. `wp_row` is the WP row of the PR, or None.
    `head` is the head SHA (for claims), `ci` the ci_state() of the head, and
    `now` the current time; each may be None (then that check is skipped)."""
    n = pr["number"]
    ref = f"PR #{n}"
    labels = set(wp_row["labels"]) if wp_row else set()
    labels |= {l["name"] for l in pr.get("labels", [])}
    if "status:escalated" in labels:
        return []
    latest, _ = ghlib.verdicts(comments)
    l1, l2, dlg = latest.get("L1"), latest.get("L2"), latest.get("D")
    last_verdict = max((c["created_at"] for c in (l1, l2, dlg) if c), default=None)
    claim = live_claim(comments, head, now, last_verdict)
    decided_fix = overruled = False
    if claim:
        if claim["kind"] == "review":
            return [wait(ref, "a reviewer runs")]
        if claim["kind"] == "fix":
            return [wait(ref, "a fix round runs")]
        if claim["result"] is None:
            return [action("needs-human", ref, "developer",
                           note=f"escalated: answer with `qizzical decide {n} fix|overrule`")]
        decided_fix = claim["result"] == "fix"
        overruled = claim["result"] == "overrule"
    if overruled:
        review = {"verdict": "approve"}
    elif NEEDS_L2 in labels:
        # Section 4.4: one reviewer, L2. It also does the L1 checks. A label
        # that arrived after an L1 review on this head starts it there.
        if not fresh(l2, pushed_at):
            return [action("do-L2", ref, "pr-reviewer", "opus", claim=f"claim review {n}")]
        review = l2
    else:
        if not fresh(l1, pushed_at):
            return [action("start-L1", ref, "pr-reviewer", "sonnet", claim=f"claim review {n}")]
        review = l1
        # A stale L2 changes still fails merge gate 3, so a new L2 must
        # replace it once L1 approves.
        if l1["verdict"] == "approve" and l2 is not None and l2["verdict"] == "changes":
            if l2["created_at"] < l1["created_at"]:
                return [action("do-L2", ref, "pr-reviewer", "opus", claim=f"claim review {n}")]
            review = l2
    who = "L2" if review is l2 else "L1"
    model = model_of(labels)
    if review["verdict"] == "approve":
        if pr.get("draft"):
            # CI runs only on a ready PR (section 4.11).
            return [action("mark-ready", ref, "orchestrator",
                           note="CI starts when the PR is ready")]
        if not human_ok:
            d = delegate_step(n, ref, comments, dlg, pushed_at, labels, decided_fix)
            if d:
                return d
        state, detail = ci or ("green", "")
        if state == "red":
            return [action("fix-round", ref, "implementer", model, note=f"CI is red: {detail}",
                           effort=effort_of(labels), claim=f"claim fix {n}",
                           prompt=f"Fix round on PR #{n}. CI is red: {detail}. "
                                  "Read the failing job's log, fix the cause, and push.")]
        if state == "base-red":
            # No code change of the PR fixes a check that the base fails too.
            return [action("needs-human", ref, "developer", note=detail)]
        if state in ("pending", "none"):
            return [wait(ref, f"CI: {detail}")]
        note = "CI is out of minutes: run local-ci and pass --local-ci (4.10)" \
            if state == "out-of-minutes" else ""
        return [action("merge-gate", ref, "orchestrator", note=note)]
    # The verdict of the reviewing layer reads changes.
    rounds = max(0, verdict_count(comments, who) - 1)
    if not decided_fix:
        if who == "L2":
            # Section 4.5: one fix round at once when no finding needs a
            # decision; else, and on a second L2 changes, the developer decides.
            if verdict_count(comments, "L2", "changes") >= 2:
                return [action("escalate", ref, "developer", claim=f"claim decision {n}",
                               note="second L2 changes after a fix round (4.5)")]
            if l2_needs_decision(l2.get("body")):
                return [action("escalate", ref, "developer", claim=f"claim decision {n}",
                               note="an L2 finding needs a decision (4.5)")]
        if rounds >= MAX_ROUNDS:
            return [action("escalate", ref, "developer", claim=f"claim decision {n}",
                           note=f"{rounds} fix rounds without a pass (4.5)")]
    fix_claim = f"claim fix {n}"
    note = f"round {rounds + 1}, {who} says changes" + \
        (", no decision needed" if who == "L2" and not decided_fix else "") + \
        (", the developer decided fix" if decided_fix else "")
    if "model:haiku" in labels and rounds >= 1:
        # Section 4.8: the claim relabels the WP, in the same step.
        model = "sonnet"
        fix_claim += " --relabel sonnet"
        note += ", relabel to model:sonnet (4.8)"
    return [action("fix-round", ref, "implementer", model, note=note,
                   effort=effort_of(labels), claim=fix_claim)]


def delegate_step(n, ref, comments, dlg, pushed_at, labels, decided_fix):
    """Section 4.6, gate 4: a needs-human PR that the reviewer approved gets
    the delegate's review, on opus, before the developer. None when the
    delegate approved on this head (then gate 4 passes)."""
    if not fresh(dlg, pushed_at):
        return [action("do-delegate", ref, "delegate-reviewer", "opus", claim=f"claim review {n}",
                       prompt=f"Delegate review PR #{n}.")]
    if dlg["verdict"] == "approve":
        return None
    if dlg["verdict"] == "escalate" or (verdict_count(comments, "D", "changes") >= 2 and not decided_fix):
        why = "the delegate escalated" if dlg["verdict"] == "escalate" else "second delegate changes"
        return [action("escalate", ref, "developer", claim=f"claim decision {n}",
                       note=f"{why}: answer with `qizzical decide {n} fix|overrule`")]
    return [action("fix-round", ref, "implementer", model_of(labels), effort=effort_of(labels),
                   claim=f"claim fix {n}", note="the delegate says changes",
                   prompt=f"Fix round on PR #{n}. Fix the findings of the latest delegate review.")]


def freeze_actions(freezes):
    """One `freeze` line for each open audit merge freeze."""
    return [action("freeze", f"#{f['number']}", "orchestrator",
                   note="audit merge freeze: merge-gate fails every PR, "
                        "so no WP starts; the audit lead lifts it")
            for f in freezes]


def plan(rows, prs, pr_info, running=None, limit=DEFAULT_LIMIT, freezes=()):
    """All actions. `pr_info` is {pr number: (comments, pushed_at, human_ok[,
    head, ci, now])}. With `running` None, the running implementers are the
    WPs with `status:in-progress` and no PR, and the live fix claims."""
    out = freeze_actions(freezes)
    for pr in prs:
        if pr["number"] not in pr_info:
            continue
        wp_row = next((r for r in rows if r["state"] == "open" and r["kind"] == "wp"
                       and r.get("pr") == pr["number"]), None)
        if pr.get("draft") and wp_row is None:
            continue    # A draft that is not a WP's PR is not ours to drive.
        out += pr_actions(pr, wp_row, *pr_info[pr["number"]])
    if running is None:
        running = sum(1 for r in rows if r["state"] == "open" and r["kind"] == "wp"
                      and r.get("wp_state") == "in-progress" and not r.get("pr")) + \
            sum(1 for a in out if a["action"] == "wait" and a["note"] == "a fix round runs")
    if not freezes:
        out += start_actions(rows, running, limit)
    return out


def collect_pr(pr, row, now=None):
    """(comments, pushed_at, human_ok, head, ci, now) from the network."""
    n = pr["number"]
    head = pr["head"]["sha"]
    comments = ghlib.pages(f"issues/{n}/comments")
    commits = ghlib.pages(f"pulls/{n}/commits")
    pushed = ghlib.pushed_at(head, commits[-1])
    labels = {l["name"] for l in pr["labels"]} | (set(row["labels"]) if row else set())
    approved = [r["user"]["login"] for r in ghlib.pages(f"pulls/{n}/reviews")
                if r["state"] == "APPROVED" and r["commit_id"] == head]
    latest, _ = ghlib.verdicts(comments)
    ok, _ = ghlib.gate_human(labels, approved, latest.get("L2"), latest.get("D"), pushed)
    ci = None if pr.get("draft") else ghlib.ci_of(head, pr["base"]["ref"])
    return comments, pushed, ok, head, ci, now


def format_line(a):
    line = f"{a['action']:<18} {a['ref']:<16} {a['agent']:<13} {a['model']}"
    if a["effort"] != "-":
        line += f"  {a['effort']}"
    return line + (f"  ({a['note']})" if a["note"] else "")


def format_brief(a):
    """One line with everything the orchestrator needs to act: no JSON parsing.
    `start-implementer #7 [WP-1] implementer sonnet medium | isolation=worktree | prompt: WP-1, issue #7.`
    The note comes before the prompt, so the prompt is the last part of the line."""
    d = dispatch(a)
    head = f"{a['action']} {a['ref']} {a['agent']}"
    if a["model"] != "-":
        head += f" {a['model']}"
    if a["effort"] != "-":
        head += f" {a['effort']}"
    parts = [head]
    if d["isolation"]:
        parts.append(f"isolation={d['isolation']}")
    if d.get("claim"):
        parts.append(f"claim: qizzical {d['claim']}")
    if a["note"]:
        parts.append(a["note"])
    if d["prompt"]:
        parts.append(f"prompt: {d['prompt']}")
    return " | ".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--running", type=int, default=None,
                    help="implementers that run now (default: counted from the claims)")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                    help=f"most implementers at once (default {DEFAULT_LIMIT})")
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--brief", action="store_true",
                     help="one line per action, with the prompt and isolation")
    args = ap.parse_args()

    issues = scrum.fetch_issues()
    rows = scrum.build(issues, scrum.fetch_links(issues))
    prs = scrum.fetch_open_prs()
    scrum.finish_flags(rows, prs)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    info = {}
    for pr in prs:
        row = next((r for r in rows if r["state"] == "open" and r["kind"] == "wp"
                    and r.get("pr") == pr["number"]), None)
        if pr.get("draft") and row is None:
            continue
        info[pr["number"]] = collect_pr(pr, row, now)
    actions = plan(rows, prs, info, args.running, args.limit,
                   ghlib.freezes_of(issues))
    if args.json:
        json.dump([dispatch(a) for a in actions], sys.stdout, indent=1)
        print()
    else:
        for a in actions:
            print(format_brief(a) if args.brief else format_line(a))
        if not actions:
            print("nothing to do")


if __name__ == "__main__":
    main()
