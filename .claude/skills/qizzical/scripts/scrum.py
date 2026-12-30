#!/usr/bin/env python3
"""Backlog tool for the /qizzical scrum skill.

    .claude/skills/qizzical/scripts/scrum.py snapshot [--json] [--fix-status]
                                              print the backlog digest
    .claude/skills/qizzical/scripts/scrum.py apply PLAN.json [--dry-run]
                                              apply the agreed plan
    .claude/skills/qizzical/scripts/scrum.py links [--apply]         add the blocked-by links that
                                              the "Depends on" texts name
    .claude/skills/qizzical/scripts/scrum.py labels                  create every label of the process

Needs only python3 and an authenticated `gh`. It uses the REST API
(`gh api`), because GraphQL is not available in cloud sessions. The
repository comes from .claude/skills/qizzical/scripts/ghlib.py.

`snapshot` also names the audit merge freeze (an open issue with the label
`audit:freeze`, .claude/skills/qizzical/docs/adversarial-review.md step 0) at the top and in
the orchestrate queue, and holds it under "freezes" in the JSON. Such an
issue counts as an "ops" row and never as a WP candidate.

Plan file (JSON), one entry per issue. Every key except "issue" is optional:

    {"issues": [
      {"issue": 315, "priority": "p1", "comment": "Next after WP-5."},
      {"issue": 231, "add": ["icebox"], "remove": ["enhancement"]},
      {"issue": 494, "close": "not_planned", "comment": "Done in #520."},
      {"issue": 640, "blocked_by": [629]},
      {"issue": 523, "priority": "p0",
       "wp": {"model": "sonnet", "effort": "medium", "l2": true,
              "body": "## Goal\\n...\\n## Out of scope\\n..."}},
      {"issue": 717, "l2": false}
    ]}

Before each "close", `apply` prints a warning line for every open issue
that has a blocked-by link to the closed issue, and for every open issue
whose "Owned files" overlap the closed issue's. It warns only; the close
goes ahead, in a dry run and in a real run alike.

"blocked_by" lists issue numbers that block this issue; `apply` adds each
missing blocked-by link. A "wp" conversion also links the open blockers
that its "Depends on" section names. The links are the dependencies
(.claude/skills/qizzical/docs/process.md section 3.1).

"priority" is p0, p1, p2, or p3 (or "none" to clear it). Setting it removes
the other priority labels. "close" is "completed" or "not_planned". An entry
with "close" also removes every `status:*` label of the issue, when the issue
is closed already too.

"wp" turns a non-WP issue into a work package in place: the title gets the
next free `[WP-NN]` prefix, the body becomes the WP sections followed by the
original text under "## Original report", and the labels `wp` and
`model:<model>` are added. An optional "effort" (low, medium, high) sets the
label `effort:<effort>` and removes the other `effort:*` labels. The body must have every WP section
(.claude/skills/qizzical/docs/process.md section 3.1).

"l2" decides the layer-2 review (.claude/skills/qizzical/docs/process.md section 3.2):
true sets the label `needs-L2`, false removes it. Every "wp" entry holds
"l2" as true or false; `apply` refuses one without it. An entry for an
existing WP can hold "l2" at the top level, beside "issue"; `apply` refuses
that key on an issue that is not a WP.

`apply` refuses the whole plan when a "wp" entry owns a tracked file that
matches the `contract` setting and the issue would not have the label
`contract` (put it in "add"). For an issue that is a WP already, the Owned
files of its current body count.

The snapshot ends with the orchestrator's state (reference/run.md): each
open WP as blocked, ready, in progress, in review (with its PR), or
escalated, and each `status:*` label that disagrees. Only /qizzical owns
`status:*` labels, so only it passes --fix-status, which sets the label
that the snapshot computed. One case needs a person, and the flag leaves it
alone: `status:in-review` with no open PR.

`apply` ends with the same computation and the same writes as --fix-status,
for the WPs that the plan touched only: the issue of each "issues" entry,
each issue of "open", and each WP that depends on an issue that the plan
closes. It prints `#N: status:<state>` for each change. A dry run prints the
changes and makes none; an issue that "open" has yet to create shows as
`#new`. Every other WP keeps its label.

`status:in-progress` with no open PR is stale when the event that set the
label is older than ghlib.CLAIM_HOURS: the snapshot flags it with its age,
and --fix-status sets `status:ready`, or `status:blocked` when a blocker is
open. The snapshot cannot see a running agent, so the age alone decides.
A younger label, or events that cannot be read, change nothing.

Dependencies are GitHub's blocked-by links. A WP is blocked while one of
its blockers is open; a closed blocker no longer blocks, whatever the close
reason. A WP with no links falls back to its "Depends on" text, and is
flagged until `links --apply` adds the links that the text names. When
links and text disagree, the links win and the row is flagged. In the
text, a pull request ("PR #697") does not count, and a number that is not
an issue is flagged.

`apply` refuses `status:*` labels (they belong to /qizzical), issues
with a label that starts with `upstream` (a human sends those), and label names that do not
exist. A run that stops part way can be run again: labels, closes, and WP
conversions are idempotent, and a comment that is already on the issue is not
posted twice.

Two more top-level lists trim the backlog beyond the existing issues. Both
are optional, and "issues" is optional when one of them is given:

    {"open": [
      {"title": "Split the export out of WP-7", "body": "## Problem\n...",
       "labels": ["bug", "priority:p2"]}
     ],
     "close_pr": [
      {"pr": 88, "comment": "The work left the repo (scrum of 2026-12-13)."},
      {"pr": 91, "comment": "Superseded by #95.", "force": true}
     ]}

"open" creates an issue for each entry. "title" and "body" are required;
"labels" (a list) sets the labels at creation, so the priority comes with
the issue. `apply` refuses an unknown label, a `status:*` label, and an
`upstream*` label, as for the "issues" entries. An open issue with the same
title counts as done: a rerun opens no duplicate. The body gets the footer.

"close_pr" closes each pull request after it posts "comment" (with the
marker and the footer) on it. It never merges and never reopens: a PR
that is closed or merged is left alone. A PR that is not a draft, or that
has a review in progress (a live `claim:review` on its head, see
.claude/skills/qizzical/docs/process.md section 3.4), is skipped with the
reason, unless its entry holds "force": true. A comment that is already
on the PR is not posted twice.
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closure  # noqa: E402
import ghlib  # noqa: E402
import owned  # noqa: E402

STALE_DAYS = 30
MARKER = "<!-- scrum -->"
FOOTER = "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"

PRIORITY = {
    "p0": ("priority:p0", "b60205", "Do now: it blocks other work or the release"),
    "p1": ("priority:p1", "d93f0b", "Next up: start when a slot is free"),
    "p2": ("priority:p2", "fbca04", "Later: planned, not next"),
    "p3": ("priority:p3", "c2e0c6", "Someday: wanted, no plan"),
}
ICEBOX = ("icebox", "bfd4f2", "Parked on purpose: not in the active backlog")
QI = ("QI", "5319e7", "Quality improvement: measure or improve how the project is built")
EFFORTS = ("low", "medium", "high")  # .claude/skills/qizzical/docs/process.md section 3.2
EFFORT_LABELS = [(f"effort:{e}", "5319e7", f"Implementer effort: {e}") for e in EFFORTS]
# .claude/skills/qizzical/docs/process.md section 3.2: the PR of the WP gets an L2 review.
NEEDS_L2 = ("needs-L2", "0e8a16", "The PR of this WP gets a layer-2 review")
# .claude/skills/qizzical/docs/process.md section 8.2: the WP writes the tests of a story-first
# epic, so the orchestrator starts a test-author for it.
TEST_WP = ("test-wp", "1d76db", "The WP writes the tests of a story-first epic")
OWN_LABELS = list(PRIORITY.values()) + [ICEBOX, QI] + EFFORT_LABELS + [NEEDS_L2, TEST_WP]
MODELS = ("haiku", "sonnet", "opus")  # .claude/skills/qizzical/docs/process.md section 4.8
# The labels that the process and its scripts read or write, besides OWN_LABELS.
# `scrum.py labels` and the install create all of them.
PROCESS_LABELS = (
    [("wp", "0e8a16", "A work package: qizzical may start it"),
     ("epic", "3e4b9e", "A phase or epic: it takes no priority"),
     ("contract", "d4c5f9", "Changes a contract file"),
     ("needs-human", "e99695", "The developer decides before merge"),
     ("human-approved", "0e8a16", "The developer approved the merge"),
     ("ci:billing", "bfdadc", "CI cannot run (out of minutes): the local CI stands in"),
     ("audit:freeze", "b60205", "An audit holds the merge freeze")]
    + [(f"status:{st}", "c5def5", f"WP state: {st}")
       for st in ("blocked", "ready", "in-progress", "in-review", "escalated")]
    + [(f"model:{m}", "ededed", f"Implementer model: {m}") for m in MODELS]
)
WP_SECTIONS = ("Goal", "Depends on", "Owned files", "Acceptance criteria",
               "Out of scope")
KIND_ORDER = ["wp", "bug", "audit", "qi", "other", "epic", "future", "ops",
              "upstream"]
# Kinds that may become a WP. Epics, future ideas, ops notices (the
# ci:billing issue of /qizzical), and upstream reports may not.
CANDIDATE_KINDS = ("bug", "audit", "qi", "other")

DEP_ID = re.compile(rf"(?<![\w/.-])({ghlib.ID})(?![\w-])")
# A pull request named in a "Depends on" line, as in "from the tests, PR #697".
PR_REF = re.compile(r"\b(?:PR|pull request)\s+#\d+", re.I)
STATUSES = ("blocked", "ready", "in-progress", "in-review", "escalated")


def fetch_issues(state="all"):
    """Every issue, or only the `open` ones. Pull requests are dropped."""
    return [i for i in ghlib.pages(f"issues?state={state}") if "pull_request" not in i]


def fetch_open_prs():
    return ghlib.pages("pulls?state=open")


def fetch_merged_prs():
    return [p for p in ghlib.pages("pulls?state=closed") if p.get("merged_at")]


def days_since(stamp):
    then = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - then).days


def kind_of(issue, labels):
    title = issue["title"]
    if any(lb.startswith("upstream") for lb in labels):
        return "upstream"
    if "ci:billing" in labels or title.startswith("[ops]") or ghlib.FREEZE_LABEL in labels:
        return "ops"
    if "wp" in labels:
        return "wp"
    if "epic" in labels:
        return "epic"
    if "bug" in labels or title.lower().startswith("[bug]"):
        return "bug"
    if "audit" in labels or title.startswith("[Audit]"):
        return "audit"
    if "QI" in labels or title.startswith("[QI]"):
        return "qi"
    if title.lower().startswith("future"):
        return "future"
    return "other"


def next_wp_number(issues):
    nums = [int(m.group(1)) for i in issues
            if (m := re.match(r"\[WP-(\d+)[a-z]?\]", i["title"]))]
    return max(nums, default=0) + 1


def fetch_links(issues):
    """{number: [blocker issue]} for each open WP that has blocked-by links.
    The issue list carries a summary; only linked issues need a call."""
    out = {}
    for i in issues:
        summary = i.get("issue_dependencies_summary") or {}
        if i["state"] == "open" and summary.get("total_blocked_by"):
            out[i["number"]] = ghlib.pages(f"issues/{i['number']}/dependencies/blocked_by")
    return out


def id_index(issues):
    """{WP ID: issue number}. The list is newest first. Walk it oldest
    first, so that a reused ID resolves to the newest issue that has it."""
    by_id = {}
    for i in reversed(issues):
        tid = ghlib.title_id(i["title"])
        if tid:
            by_id[tid] = i["number"]
    return by_id


def text_deps(issue, by_id):
    """(numbers, unknown IDs) named in the "Depends on" section."""
    text = PR_REF.sub("", ghlib.section(issue["body"], "Depends on") or "")
    nums = {int(n) for n in re.findall(r"#(\d+)", text)}
    unknown = []
    for ref in DEP_ID.findall(text):
        if ref.upper() in by_id:
            nums.add(by_id[ref.upper()])
        else:
            unknown.append(ref)
    nums.discard(issue["number"])
    return nums, unknown


def patterns_overlap(a, b):
    """True when two owned-file patterns (path, glob, or folder) can name the same file."""
    if owned.match(a.rstrip("*"), b) or owned.match(b.rstrip("*"), a):
        return True
    # Globs: compare the literal part before the first "*".
    pa, pb = a.split("*")[0], b.split("*")[0]
    return ("*" in a or "*" in b) and (pa.startswith(pb) or pb.startswith(pa)) and bool(pa and pb)


def owned_of(issue):
    return owned.parse(ghlib.section(issue.get("body"), "Owned files"))[0]


def close_warnings(closing, issues, links, also_closing=()):
    """Warnings for closing issue number `closing`: the open issues that
    have a blocked-by link to it, and the open issues whose Owned files
    overlap its own. `issues` is every issue, `links` is {number: [blocker]}
    as fetch_links returns it, `also_closing` the issues that the same plan
    closes (they need no warning). Returns a list of lines."""
    by_num = {i["number"]: i for i in issues}
    mine = owned_of(by_num[closing]) if closing in by_num else []
    out = []
    for i in sorted(issues, key=lambda i: i["number"]):
        n = i["number"]
        if n == closing or n in also_closing or i["state"] != "open":
            continue
        if any(b["number"] == closing for b in links.get(n, [])):
            out.append(f"warning: #{n} is blocked by #{closing}, which this plan closes")
        shared = sorted({f"{a} / {b}" if a != b else a for a in mine for b in owned_of(i)
                         if patterns_overlap(a, b)})
        if shared:
            out.append(f"warning: #{n} shares owned files with #{closing}: " + ", ".join(shared))
    return out


def build(issues, links=None):
    """One row for each issue, with the computed fields.

    The blocked-by links of GitHub decide readiness: a WP is blocked while
    one of its blockers is open. A closed blocker no longer blocks, whatever
    the close reason (GitHub's rule). A WP with no links falls back to its
    "Depends on" text, with a flag, until `scrum.py links --apply` adds them.
    When both exist and disagree, the row is flagged."""
    links = links or {}
    by_id = id_index(issues)
    by_num = {i["number"]: i for i in issues}

    rows = []
    for i in issues:
        labels = {lab["name"] for lab in i["labels"]}
        row = {
            "number": i["number"],
            "title": i["title"],
            "state": i["state"],
            "state_reason": i.get("state_reason"),
            "labels": sorted(labels),
            "kind": kind_of(i, labels),
            "age": days_since(i["created_at"]),
            "idle": days_since(i["updated_at"]),
            "comments": i["comments"],
            "priority": next(
                (k for k, v in PRIORITY.items() if v[0] in labels), None
            ),
            "icebox": "icebox" in labels,
            "needs_human": "needs-human" in labels,
            "needs_l2": NEEDS_L2[0] in labels,
            "deps": [],
            "text_deps": [],
            "linked": False,
            "open_deps": [],
            "unknown_deps": [],
            "flags": [],
        }
        if row["state"] == "open" and row["kind"] == "wp":
            nums, unknown = text_deps(i, by_id)
            row["unknown_deps"] = unknown
            known = set()
            for n in sorted(nums):
                if n in by_num:
                    known.add(n)
                else:
                    row["unknown_deps"].append(f"#{n}")
            row["text_deps"] = sorted(known)
            if i["number"] in links:
                blockers = links[i["number"]]
                row["linked"] = True
                row["deps"] = sorted(b["number"] for b in blockers)
                row["open_deps"] = sorted(b["number"] for b in blockers if b["state"] == "open")
                # Compare open blockers only: a closed one blocks nothing,
                # and prose names closed issues as history ("from the Mod-4
                # tests").
                text_open = {n for n in known if by_num[n]["state"] == "open"}
                if set(row["open_deps"]) != text_open:
                    row["flags"].append(
                        "links and text disagree on open blockers: links "
                        + (",".join(f"#{n}" for n in row["open_deps"]) or "none")
                        + "; text " + (",".join(f"#{n}" for n in sorted(text_open)) or "none"))
            else:
                row["deps"] = sorted(known)
                row["open_deps"] = [n for n in row["deps"] if by_num[n]["state"] == "open"]
                if row["open_deps"]:
                    row["flags"].append("no blocked-by links (run scrum.py links)")
            for need in ("Acceptance criteria", "Owned files"):
                if ghlib.section(i["body"], need) is None:
                    row["flags"].append(f"no '{need}' section")
        rows.append(row)
    return rows


def link_plan(rows, by_num):
    """[(wp number, blocker number)] of the links to open blockers that the
    "Depends on" text names and GitHub lacks. A closed blocker gets no link:
    it blocks nothing, and prose often names closed issues as history. Links
    that the text does not name stay: the links win, and the snapshot flags
    the difference."""
    plan = []
    for r in rows:
        if r["state"] == "open" and r["kind"] == "wp":
            have = set(r["deps"]) if r["linked"] else set()
            plan += [(r["number"], n) for n in r["text_deps"]
                     if n not in have and by_num[n]["state"] == "open"]
    return plan


def open_pr_of(row, prs):
    """The number of the open PR that names this issue (a leading `Closes #N`
    line, or the issue's [ID] at the start of the PR title), or None."""
    tid = ghlib.title_id(row["title"])
    for p in prs:
        if row["number"] in ghlib.closing_lines(p.get("body")):
            return p["number"]
        if tid and ghlib.title_id(p["title"]) == tid:
            return p["number"]
    return None


def status_of(row):
    """(state, expected label or None, note) for an open WP. The label is
    None when only a person can decide."""
    have = [l.split(":", 1)[1] for l in row["labels"] if l.startswith("status:")]
    if "escalated" in have:
        return "escalated", "escalated", ""
    if row.get("pr"):
        return "in-review", "in-review", f"PR #{row['pr']}"
    if "in-review" in have:
        return "in-review", None, "status:in-review but no open PR"
    if "in-progress" in have:
        return "in-progress", "in-progress", ""
    if row["open_deps"]:
        return "blocked", "blocked", ""
    return "ready", "ready", ""


def finish_flags(rows, prs):
    for r in rows:
        if r["state"] != "open":
            continue
        if r["kind"] not in ("upstream", "epic", "ops") and not r["icebox"] \
                and not r["priority"]:
            r["flags"].append("no priority")
        if r["idle"] > STALE_DAYS:
            r["flags"].append(f"idle {r['idle']}d")
        if r["kind"] == "wp":
            if r["unknown_deps"]:
                r["flags"].append("unknown deps: " + ", ".join(r["unknown_deps"]))
            r["readiness"] = "blocked" if r["open_deps"] else "ready"
            r["pr"] = open_pr_of(r, prs)
            if r["pr"]:
                r["readiness"] = "in PR"
            for s in ("status:in-progress", "status:in-review", "status:escalated"):
                if s in r["labels"]:
                    r["readiness"] = s.split(":")[1]
            if not r["icebox"]:
                state, want, note = status_of(r)
                have = sorted(l for l in r["labels"] if l.startswith("status:"))
                r["wp_state"] = state
                r["status_note"] = note
                r["status_fix"] = None
                if want is None:
                    r["flags"].append(note)
                elif have != [f"status:{want}"]:
                    r["status_fix"] = f"status:{want}"
                    r["flags"].append(f"label should be status:{want}"
                                      + (f" (has {', '.join(have)})" if have else ""))


def label_since(number, label):
    """When the newest event set `label` on the issue, or None when no event
    says so or the events cannot be read."""
    try:
        events = ghlib.pages(f"issues/{number}/events")
    except (SystemExit, ValueError):  # ghlib.gh exits on a failed call
        return None
    return max((e["created_at"] for e in events if e.get("event") == "labeled"
                and (e.get("label") or {}).get("name") == label), default=None)


def flag_stale_starts(rows, now):
    """Flag each WP that holds `status:in-progress` with no open PR for longer
    than ghlib.CLAIM_HOURS, and set its "status_fix". Run after finish_flags.
    Only the events of those WPs are read."""
    for r in rows:
        if r.get("wp_state") != "in-progress" or r.get("pr"):
            continue
        since = label_since(r["number"], "status:in-progress")
        if since is None:
            continue
        age = ghlib.hours_between(since, now)
        if age <= ghlib.CLAIM_HOURS:
            continue
        want = "status:blocked" if r["open_deps"] else "status:ready"
        r["status_fix"] = want
        r["flags"].append(f"stale status:in-progress: set {int(age)}h ago, no open PR; "
                          f"should be {want}")


def prio_key(r):
    p = r["priority"]
    return (p if p else "p9", r["number"])


def fmt_row(r):
    pr = r["priority"] or "--"
    bits = []
    if r["kind"] == "wp":
        extra = r.get("readiness", "")
        if r["open_deps"]:
            extra += " on " + ",".join(f"#{n}" for n in r["open_deps"])
        bits.append(extra)
    if r["needs_human"]:
        bits.append("needs-human")
    if r["kind"] == "wp" and r.get("needs_l2"):
        bits.append(NEEDS_L2[0])
    if r["icebox"]:
        bits.append("icebox")
    bits += r["flags"]
    note = f"  [{'; '.join(b for b in bits if b)}]" if bits else ""
    return f"  {pr:>3}  #{r['number']:<4} {r['title'][:88]}{note}"


def is_candidate(r):
    return r["state"] == "open" and r["kind"] in CANDIDATE_KINDS \
        and not r["icebox"]


def cmd_snapshot(args):
    issues = fetch_issues()
    rows = build(issues, fetch_links(issues))
    prs = fetch_open_prs()
    finish_flags(rows, prs)
    flag_stale_starts(rows, now_stamp())
    open_rows = [r for r in rows if r["state"] == "open"]
    next_wp = next_wp_number(issues)
    freezes = ghlib.freezes_of(issues)

    if args.json:
        if args.fix_status:
            fix_status(open_rows, out=sys.stderr)
        json.dump(
            {"repo": ghlib.REPO, "next_wp": next_wp, "freezes": freezes,
             "open": open_rows,
             "open_prs": [{"number": p["number"], "title": p["title"],
                           "draft": p["draft"], "base": p["base"]["ref"],
                           "idle": days_since(p["updated_at"])} for p in prs]},
            sys.stdout, indent=1)
        print()
        return

    closed = sorted(
        (i for i in issues if i["state"] == "closed" and i.get("closed_at")),
        key=lambda i: i["closed_at"], reverse=True)
    print(f"# Backlog digest for {ghlib.REPO}: {len(open_rows)} open issues, "
          f"{len(prs)} open PRs\n")

    print("## Audit merge freeze")
    print_freezes(freezes)

    print("\n## Open PRs")
    for p in prs:
        print(f"  #{p['number']:<4} {p['title'][:80]}  -> {p['base']['ref']}"
              f"{' (draft)' if p['draft'] else ''}, idle {days_since(p['updated_at'])}d")
    if not prs:
        print("  none")

    print("\n## Closed in the last 7 days")
    recent = [i for i in closed if days_since(i["closed_at"]) <= 7]
    for i in recent[:15]:
        print(f"  #{i['number']:<4} {i['title'][:88]}")
    if not recent:
        print("  none")

    for kind in KIND_ORDER:
        group = sorted((r for r in open_rows if r["kind"] == kind and not r["icebox"]),
                       key=prio_key)
        if group:
            print(f"\n## {kind} ({len(group)})")
            for r in group:
                print(fmt_row(r))

    ice = [r for r in open_rows if r["icebox"]]
    if ice:
        print(f"\n## icebox ({len(ice)})")
        for r in sorted(ice, key=prio_key):
            print(fmt_row(r))

    cands = sorted((r for r in open_rows if is_candidate(r)), key=prio_key)
    print(f"\n## WP candidates (not WPs yet; /qizzical cannot start them). "
          f"Next WP number: WP-{next_wp}")
    for r in cands:
        print(fmt_row(r))
    if not cands:
        print("  none")

    ready = sorted((r for r in open_rows
                    if r["kind"] == "wp" and r.get("readiness") == "ready"
                    and not r["icebox"]), key=prio_key)
    print("\n## Orchestrate queue (ready WPs, by priority then number)")
    if freezes:
        print(f"  FROZEN by {freeze_refs(freezes)}: .claude/skills/qizzical/scripts/merge-gate.py fails "
              "every merge, and .claude/skills/qizzical/scripts/orchestrate-next.py starts no WP.")
    for r in ready:
        print(fmt_row(r))
    if not ready:
        print("  none")

    print_state(open_rows)
    if args.fix_status:
        fix_status(open_rows)

    unprio = [r for r in open_rows if "no priority" in r["flags"]]
    stale = [r for r in open_rows if any(f.startswith("idle") for f in r["flags"])]
    other = [r for r in open_rows
             if any(not f.startswith("idle") and f != "no priority" for f in r["flags"])]
    hot = [r for r in cands if r["priority"] in ("p0", "p1")]
    print(f"\n## Totals"
          f"\n  without priority: {len(unprio)}"
          f"\n  p0 or p1 but not a WP: {len(hot)}"
          f"\n  idle over {STALE_DAYS} days: {len(stale)}"
          f"\n  with other flags: {len(other)}")


def freeze_refs(freezes):
    return ", ".join(f"#{f['number']}" for f in freezes)


def print_freezes(freezes):
    """The audit merge freezes (.claude/skills/qizzical/docs/adversarial-review.md, step 0)."""
    if not freezes:
        print("  none")
    for f in freezes:
        print(f"  FROZEN: #{f['number']} {f['title'][:80]}")
        print("  .claude/skills/qizzical/scripts/merge-gate.py fails every merge until the audit lead "
              "closes it (.claude/skills/qizzical/scripts/audit.py freeze close NAME).")


def print_state(open_rows):
    """The orchestrator's state (reference/run.md)."""
    wps = [r for r in open_rows if r["kind"] == "wp" and "wp_state" in r]
    print("\n## Orchestrate state (open WPs, icebox left out)")
    for state in reversed(STATUSES):
        group = sorted((r for r in wps if r["wp_state"] == state), key=prio_key)
        if not group:
            continue
        print(f"  {state} ({len(group)})")
        for r in group:
            tid = ghlib.title_id(r["title"]) or "?"
            extra = ""
            if r.get("pr"):
                extra = f"  PR #{r['pr']}"
            elif state == "blocked":
                extra = "  on " + ",".join(f"#{n}" for n in r["open_deps"])
            print(f"    {r['priority'] or '--':>3}  #{r['number']:<4} {tid:<10}{extra}")
    fixes = [r for r in wps if r.get("status_fix")]
    judge = [r for r in wps if r.get("status_note") and not r.get("status_fix")
             and r["wp_state"] == "in-review" and not r.get("pr")]
    print("  status labels to fix" + ("" if fixes else ": none"))
    for r in fixes:
        have = ", ".join(l for l in r["labels"] if l.startswith("status:")) or "none"
        print(f"    #{r['number']:<4} {have} -> {r['status_fix']}")
    for r in judge:
        print(f"    #{r['number']:<4} {r['status_note']}: decide by hand")


def fix_status(open_rows, out=None, dry_run=False):
    """Set the computed status:* label on each WP whose label disagrees.
    Only /qizzical runs this (`snapshot --fix-status` and `apply`). A dry run
    prints the changes only; a number below 1 is an issue not yet created."""
    for r in open_rows:
        want = r.get("status_fix")
        if not want:
            continue
        n = r["number"]
        if dry_run:
            print(f"#{n if n > 0 else 'new'}: {want} (dry run)", file=out)
            continue
        ghlib.api(f"issues/{n}/labels", "POST", {"labels": [want]})
        for lab in r["labels"]:
            if lab.startswith("status:") and lab != want:
                ghlib.api(f"issues/{n}/labels/{urllib.parse.quote(lab, safe='')}", "DELETE")
        print(f"#{n}: {want}", file=out)


def cmd_links(args):
    """Add the blocked-by links that the "Depends on" texts name."""
    issues = fetch_issues()
    by_num = {i["number"]: i for i in issues}
    rows = build(issues, fetch_links(issues))
    plan = link_plan(rows, by_num)
    for wp, dep in plan:
        d = by_num[dep]
        state = d["state"] + (f", {d['state_reason']}" if d.get("state_reason") else "")
        print(f"#{wp:<4} {ghlib.title_id(by_num[wp]['title']) or '':<9} blocked by "
              f"#{dep:<4} {ghlib.title_id(d['title']) or d['title'][:30]} ({state})")
    if not plan:
        print("every link that the texts name exists")
        return
    print(f"{len(plan)} link(s)" + ("" if args.apply else " (dry run; --apply adds them)"))
    if not args.apply:
        return
    failed = 0
    for wp, dep in plan:
        # The API takes the blocker's internal id, not its number.
        proc = ghlib.gh_run(
            "api", "-X", "POST", f"repos/{ghlib.REPO}/issues/{wp}/dependencies/blocked_by",
            "-F", f"issue_id={by_num[dep]['id']}")
        if proc.returncode:
            failed += 1
            print(f"#{wp} <- #{dep}: {proc.stderr.strip() or proc.stdout.strip()}")
    # Read back from the list, not the summary: the summary lags by seconds.
    for wp in sorted({wp for wp, _ in plan}):
        have = {b["number"] for b in ghlib.pages(f"issues/{wp}/dependencies/blocked_by")}
        missing = [dep for w, dep in plan if w == wp and dep not in have]
        if missing:
            failed += 1
            print(f"#{wp}: still missing " + ", ".join(f"#{n}" for n in missing))
    print("all links added" if not failed else f"{failed} problem(s)")
    sys.exit(1 if failed else 0)


def ensure_labels(wanted):
    have = {l["name"] for l in ghlib.pages("labels")}
    made = []
    for name, color, desc in wanted:
        if name not in have:
            ghlib.api("labels", "POST",
                {"name": name, "color": color, "description": desc})
            made.append(name)
    return made


def cmd_labels(_args):
    made = ensure_labels(OWN_LABELS + PROCESS_LABELS)
    print("created: " + ", ".join(made) if made else "all labels exist")


def validate(entries, known_labels):
    """Return a list of errors in the plan. An empty list means valid."""
    errs = []
    known = set(known_labels) | {v[0] for v in OWN_LABELS}
    seen = set()
    for e in entries:
        n = e.get("issue")
        if not isinstance(n, int):
            errs.append(f"entry without an integer 'issue': {e}")
            continue
        if n in seen:
            errs.append(f"#{n}: listed twice; merge the entries")
        seen.add(n)
        extra = set(e) - {"issue", "priority", "comment", "add", "remove",
                          "close", "wp", "blocked_by", "l2"}
        if extra:
            errs.append(f"#{n}: unknown keys {sorted(extra)}")
        if e.get("priority") not in (None, "none", *PRIORITY):
            errs.append(f"#{n}: bad priority {e['priority']!r}")
        deps = e.get("blocked_by", [])
        if not isinstance(deps, list) or not all(isinstance(d, int) for d in deps):
            errs.append(f"#{n}: blocked_by must be a list of issue numbers")
        elif n in deps:
            errs.append(f"#{n}: an issue cannot block itself")
        if e.get("close") not in (None, "completed", "not_planned"):
            errs.append(f"#{n}: bad close {e['close']!r}")
        for lab in e.get("add", []) + e.get("remove", []):
            if lab.startswith("status:"):
                errs.append(f"#{n}: {lab} belongs to /qizzical")
            elif lab not in known:
                errs.append(f"#{n}: no label named {lab!r}")
        if "l2" in e and not isinstance(e["l2"], bool):
            errs.append(f"#{n}: l2 must be true or false")
        wp = e.get("wp")
        if wp is not None:
            if not isinstance(wp.get("l2"), bool):
                errs.append(f"#{n}: wp.l2 must be true or false (does the PR need L2?)")
            if "l2" in e:
                errs.append(f"#{n}: give l2 in wp only, not at the top as well")
            if e.get("close"):
                errs.append(f"#{n}: cannot both close and convert to a WP")
            if wp.get("model") not in MODELS:
                errs.append(f"#{n}: wp.model must be one of {MODELS}")
            if wp.get("effort") not in (None, *EFFORTS):
                errs.append(f"#{n}: wp.effort must be one of {EFFORTS}")
            if wp.get("model") == "haiku" and "needs-human" in e.get("add", []):
                errs.append(f"#{n}: a needs-human WP cannot be haiku (section 4.8)")
            missing = [s for s in WP_SECTIONS
                       if ghlib.section(wp.get("body", ""), s) is None]
            if missing:
                errs.append(f"#{n}: wp.body lacks sections {missing}")
    return errs


OPEN_KEYS = {"title", "body", "labels"}
CLOSE_PR_KEYS = {"pr", "comment", "force"}


def validate_open(entries, known_labels):
    """Errors in the plan's "open" list (issues to create)."""
    if not isinstance(entries, list):
        return ["open must be a list"]
    errs = []
    known = set(known_labels) | {v[0] for v in OWN_LABELS}
    titles = set()
    for k, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            errs.append(f"open {k}: an entry must be an object")
            continue
        title = e.get("title")
        where = f"open {k} ({title!r})" if isinstance(title, str) else f"open {k}"
        extra = set(e) - OPEN_KEYS
        if extra:
            errs.append(f"{where}: unknown keys {sorted(extra)}")
        if not isinstance(title, str) or not title.strip():
            errs.append(f"{where}: needs a title")
        elif title.strip() in titles:
            errs.append(f"{where}: listed twice; merge the entries")
        else:
            titles.add(title.strip())
        if not isinstance(e.get("body"), str) or not e["body"].strip():
            errs.append(f"{where}: needs a body")
        labels = e.get("labels", [])
        if not isinstance(labels, list) or not all(isinstance(l, str) for l in labels):
            errs.append(f"{where}: labels must be a list of label names")
            continue
        for lab in labels:
            if lab.startswith("status:"):
                errs.append(f"{where}: {lab} belongs to /qizzical")
            elif lab.startswith("upstream"):
                errs.append(f"{where}: {lab} is a human's label")
            elif lab not in known:
                errs.append(f"{where}: no label named {lab!r}")
        if len([l for l in labels if l in {v[0] for v in PRIORITY.values()}]) > 1:
            errs.append(f"{where}: more than one priority label")
    return errs


def validate_close_pr(entries):
    """Errors in the plan's "close_pr" list (pull requests to close)."""
    if not isinstance(entries, list):
        return ["close_pr must be a list"]
    errs = []
    seen = set()
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("pr"), int) \
                or isinstance(e.get("pr"), bool):
            errs.append(f"close_pr entry without an integer 'pr': {e}")
            continue
        n = e["pr"]
        if n in seen:
            errs.append(f"PR #{n}: listed twice; merge the entries")
        seen.add(n)
        extra = set(e) - CLOSE_PR_KEYS
        if extra:
            errs.append(f"PR #{n}: unknown keys {sorted(extra)}")
        if not isinstance(e.get("comment"), str) or not e["comment"].strip():
            errs.append(f"PR #{n}: needs a comment")
        if "force" in e and not isinstance(e["force"], bool):
            errs.append(f"PR #{n}: force must be true or false")
    return errs


def now_stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def review_in_progress(comments, head, now):
    """The live `claim:review` comment on `head`, or None. A verdict after
    the claim ends it, and so does age (ghlib.CLAIM_HOURS), as in
    orchestrate-next.py."""
    c = ghlib.latest_claim(comments, head)
    if c is None or c["kind"] != "review":
        return None
    latest, _ = ghlib.verdicts(comments)
    last = max((v["created_at"] for v in latest.values()), default=None)
    if last and c["created_at"] < last:
        return None
    if now and ghlib.hours_between(c["created_at"], now) > ghlib.CLAIM_HOURS:
        return None
    return c


def close_pr_skip(pr, comments, entry, now):
    """Why `apply` must not close this open PR, or None. "force" overrides."""
    if entry.get("force") is True:
        return None
    why = []
    if not pr.get("draft"):
        why.append("not a draft")
    claim = review_in_progress(comments, pr["head"]["sha"], now)
    if claim:
        why.append(f"a review is in progress (claim of {claim['created_at']})")
    return "; ".join(why) or None


def pr_comment(text):
    return MARKER + "\n" + text.strip() + FOOTER


def issue_body(text):
    body = text.strip()
    return body if body.endswith(FOOTER.strip()) else body + FOOTER


def apply_open(entries, open_titles, dry_run):
    """Create the issues of the plan's "open" list. `open_titles` is
    {title: number} of the open issues; a title in it is not opened again.
    Returns (numbers of the open issues that had the title, issues made). A
    dry run returns each issue that it would make, with a number below 1."""
    there, made_issues = [], []
    for e in entries:
        title = e["title"].strip()
        labels = list(e.get("labels", []))
        if title in open_titles:
            print(f"open {title[:60]!r}: #{open_titles[title]} is open with this title; no change")
            there.append(open_titles[title])
            continue
        print(f"open {title[:60]!r}" + (f" labels {','.join(labels)}" if labels else "")
              + (" (dry run)" if dry_run else ""))
        number = -len(made_issues)
        if not dry_run:
            number = ghlib.api("issues", "POST", {
                "title": title, "body": issue_body(e["body"]), "labels": labels})["number"]
            open_titles[title] = number
            print(f"opened #{number}: {title[:60]}")
        stamp = now_stamp()
        made_issues.append({
            "number": number, "title": title, "body": issue_body(e["body"]), "state": "open",
            "labels": [{"name": lab} for lab in labels], "created_at": stamp,
            "updated_at": stamp, "comments": 0})
    return there, made_issues


def apply_close_pr(entries, prs, comments, dry_run, now):
    """Close the PRs of the plan's "close_pr" list. `prs` and `comments` are
    {number: pull request} and {number: [comment]}. Never merges, never
    reopens. Returns the numbers of the PRs that it closes (or, in a dry run,
    would close)."""
    closed = set()
    for e in entries:
        n = e["pr"]
        pr = prs[n]
        if pr.get("merged_at") or pr["state"] != "open":
            print(f"PR #{n}: already {'merged' if pr.get('merged_at') else 'closed'}; no change")
            continue
        skip = close_pr_skip(pr, comments[n], e, now)
        if skip:
            print(f"PR #{n}: skip: {skip} (give \"force\": true to close it)"
                  + (" (dry run)" if dry_run else ""))
            continue
        body = pr_comment(e["comment"])
        post = not any(c.get("body") == body for c in comments[n])
        print(f"PR #{n}: " + ("comment; " if post else "") + "close, no merge"
              + (" (forced)" if e.get("force") else "") + (" (dry run)" if dry_run else ""))
        closed.add(n)
        if dry_run:
            continue
        if post:
            ghlib.api(f"issues/{n}/comments", "POST", {"body": body})
        ghlib.api(f"pulls/{n}", "PATCH", {"state": "closed"})
        print(f"closed PR #{n}")
    return closed


def wp_change(issue, wp, number):
    """The new title and body for a WP conversion, or None if the issue is
    already a WP."""
    if ghlib.title_id(issue["title"]) or any(l["name"] == "wp" for l in issue["labels"]):
        return None
    # Drop a leading tag such as [bug] or [Audit]. The label keeps the kind.
    title = f"[WP-{number}] " + re.sub(r"^\[[^\]]*\]\s*", "", issue["title"])
    body = wp["body"].strip()
    old = (issue.get("body") or "").strip()
    if old:
        body += "\n\n## Original report\n\n" + old
    return title, body


def effort_labels(want, wp):
    """The label set after a plan entry's wp.effort: one effort:* label."""
    if wp and wp.get("effort"):
        want = {l for l in want if l not in {f"effort:{x}" for x in EFFORTS}}
        want.add(f"effort:{wp['effort']}")
    return want


def l2_labels(want, entry):
    """The label set after a plan entry's l2 (in "wp", or at the top for an
    existing WP): true adds needs-L2, false removes it, no l2 leaves it."""
    wp = entry.get("wp") or {}
    l2 = wp.get("l2", entry.get("l2"))
    if l2 is True:
        want = want | {NEEDS_L2[0]}
    elif l2 is False:
        want = want - {NEEDS_L2[0]}
    return want


def contract_errors(entry, issue):
    """The error of a "wp" entry whose WP edits a contract file and would not
    have the label `contract`, as a list (empty when there is none)."""
    wp = entry.get("wp")
    if not wp:
        return []
    have = {l["name"] for l in issue["labels"]}
    if "contract" in (have | set(entry.get("add", []))) - set(entry.get("remove", [])):
        return []
    # An issue that is a WP already keeps its body; a conversion gets the plan's.
    conv = wp_change(issue, {"body": wp.get("body") or ""}, 0)
    body = conv[1] if conv else issue.get("body")
    files = closure.owned_contracts(ghlib.section(body, "Owned files") or "")
    if not files:
        return []
    return [f"#{entry['issue']}: owns contract file(s) {', '.join(files)} "
            "and lacks the label `contract` (add it in the entry's \"add\")"]


def apply_status(issues, links, touched, closed, closed_prs, dry_run):
    """Set the status:* labels of the WPs that a plan touched, as
    `snapshot --fix-status` does. `issues` and `links` are the backlog as the
    plan leaves it: computed, not read back, so that a dry run sees it too and
    the lagging dependency summary does not count. `touched` is the set of
    issue numbers that the plan names; a WP that depends on an issue in
    `closed` joins it. A real run reads the labels of those WPs again, so
    that it keeps a status that /qizzical set meanwhile."""
    rows = build(issues, links)
    touched = touched | {r["number"] for r in rows if closed & set(r["deps"])}
    wps = {r["number"] for r in rows
           if r["number"] in touched and r["state"] == "open" and r["kind"] == "wp"}
    if not wps:
        return
    if not dry_run:
        issues = [dict(i, labels=ghlib.api(f"issues/{i['number']}")["labels"])
                  if i["number"] in wps else i for i in issues]
        rows = build(issues, links)
    rows = [r for r in rows if r["number"] in wps]
    finish_flags(rows, [p for p in fetch_open_prs() if p["number"] not in closed_prs])
    flag_stale_starts(rows, now_stamp())
    fix_status(sorted(rows, key=lambda r: r["number"]), dry_run=dry_run)


def cmd_apply(args):
    with open(args.plan) as f:
        plan = json.load(f)
    entries = plan.get("issues", [])
    opens = plan.get("open", [])
    close_prs = plan.get("close_pr", [])

    known_labels = [l["name"] for l in ghlib.pages("labels")]
    errs = validate(entries, known_labels)
    errs += validate_open(opens, known_labels)
    errs += validate_close_pr(close_prs)
    prs, pr_comments = {}, {}
    if not errs:
        for e in close_prs:
            pr = ghlib.api(f"pulls/{e['pr']}", missing_ok=True)
            if pr is None:
                errs.append(f"PR #{e['pr']}: no such pull request")
                continue
            prs[e["pr"]] = pr
            pr_comments[e["pr"]] = ghlib.pages(f"issues/{e['pr']}/comments")
    issues = {}
    for e in entries:
        if isinstance(e.get("issue"), int):
            issues[e["issue"]] = ghlib.api(f"issues/{e['issue']}")
            names = {l["name"] for l in issues[e["issue"]]["labels"]}
            if any(n.startswith("upstream") for n in names):
                errs.append(f"#{e['issue']}: upstream issues are a human's")
            errs += contract_errors(e, issues[e["issue"]])
            if "l2" in e and "wp" not in names:
                errs.append(f"#{e['issue']}: l2 at the top is for an existing WP; "
                            "convert the issue with a wp entry")
    if errs:
        sys.exit("plan refused:\n  " + "\n  ".join(errs))

    if not args.dry_run:
        made = ensure_labels(OWN_LABELS)
        if made:
            print("created labels: " + ", ".join(made))

    closing = [e["issue"] for e in entries
               if e.get("close") and issues[e["issue"]]["state"] == "open"]
    everything = fetch_issues() if entries or opens else []
    all_links = fetch_links(everything)
    after = {}  # {number: issue as the plan leaves it}
    by_num = {i["number"]: i for i in everything}
    by_id = id_index(everything)
    unknown = [f"#{e['issue']}: blocked_by #{d} is not an issue"
               for e in entries for d in e.get("blocked_by", []) if d not in by_num]
    if unknown:
        sys.exit("plan refused:\n  " + "\n  ".join(unknown))
    next_wp = next_wp_number(everything) if any("wp" in e for e in entries) else 0
    for e in entries:
        n = e["issue"]
        issue = issues[n]
        have = {l["name"] for l in issue["labels"]}
        want = set(have)
        if "priority" in e:
            want -= {v[0] for v in PRIORITY.values()}
            if e["priority"] != "none":
                want.add(PRIORITY[e["priority"]][0])
        want |= set(e.get("add", []))
        want -= set(e.get("remove", []))
        if e.get("close"):  # a closed issue holds no status:* label
            want = {l for l in want if not l.startswith("status:")}

        conv = wp_change(issue, e["wp"], next_wp) if e.get("wp") else None
        if conv:
            want |= {"wp", f"model:{e['wp']['model']}"}
            next_wp += 1
        want = effort_labels(want, e.get("wp"))
        want = l2_labels(want, e)

        # Blocked-by links (.claude/skills/qizzical/docs/process.md section 3.1): the
        # plan's list, and for a new WP the open blockers its text names.
        links = set(e.get("blocked_by", []))
        if conv:
            named, _ = text_deps({"number": n, "body": conv[1]}, by_id)
            links |= {d for d in named if d in by_num and by_num[d]["state"] == "open"}
        blockers = None
        if links:
            blockers = ghlib.pages(f"issues/{n}/dependencies/blocked_by")
            links -= {b["number"] for b in blockers}

        comment = None
        if e.get("comment"):
            comment = MARKER + "\n" + e["comment"].strip() + FOOTER
            if issue["comments"] and any(
                    c["body"] == comment for c in ghlib.pages(f"issues/{n}/comments")):
                comment = None

        after[n] = dict(issue, labels=[{"name": lab} for lab in sorted(want)])
        if conv:
            after[n]["title"], after[n]["body"] = conv
        if e.get("close"):
            after[n]["state"] = "closed"
        if blockers is not None:
            all_links = {**all_links, n: blockers + [by_num[d] for d in sorted(links)]}

        actions = []
        if conv:
            actions.append(f"title -> {conv[0][:60]!r}; WP body")
        if want != have:
            actions.append("labels +" + ",".join(sorted(want - have))
                           + " -" + ",".join(sorted(have - want)))
        if links:
            actions.append("blocked by " + ",".join(f"#{d}" for d in sorted(links)))
        if comment:
            actions.append("comment")
        if e.get("close") and issue["state"] == "open":
            actions.append("close " + e["close"])
        # Warn only: closure of Owned files (existing tests, charter, shared files).
        body = conv[1] if conv else (issue.get("body") or "")
        if (conv or "wp" in have) and issue["state"] == "open" and not e.get("close"):
            owned_text = ghlib.section(body, "Owned files") or ""
            for w in (closure.missing_tests(owned_text) + closure.charter(owned_text)
                      + closure.shared(owned_text)):
                print(w.replace("closure: ", f"closure: #{n} ", 1))
        if e.get("close") and issue["state"] == "open":
            # Warn only: a close is never refused (the same lines in a dry run and a real run).
            for w in close_warnings(n, everything, all_links, set(closing)):
                print(w)
        if not actions:
            print(f"#{n}: no change")
            continue
        print(f"#{n}: " + "; ".join(actions) + (" (dry run)" if args.dry_run else ""))
        if args.dry_run:
            continue

        if conv:
            ghlib.api(f"issues/{n}", "PATCH", {"title": conv[0], "body": conv[1]})
        # Add and remove one by one, not PUT the whole set: a PUT would undo a
        # status:* change that /qizzical made since the read above.
        if want - have:
            ghlib.api(f"issues/{n}/labels", "POST", {"labels": sorted(want - have)})
        for lab in sorted(have - want):
            if e.get("close") and lab.startswith("status:"):
                continue  # removed after the close
            ghlib.api(f"issues/{n}/labels/{urllib.parse.quote(lab, safe='')}", "DELETE")
        for d in sorted(links):
            # The API takes the blocker's internal id, not its number.
            ghlib.api(f"issues/{n}/dependencies/blocked_by", "POST", {"issue_id": by_num[d]["id"]})
        if comment:
            ghlib.api(f"issues/{n}/comments", "POST", {"body": comment})
        if e.get("close") and issue["state"] == "open":
            ghlib.api(f"issues/{n}", "PATCH",
                {"state": "closed", "state_reason": e["close"]})
        if e.get("close"):
            # Read again: /qizzical can change a status:* label after the first read.
            for lab in ghlib.api(f"issues/{n}")["labels"]:
                if lab["name"].startswith("status:"):
                    name = urllib.parse.quote(lab["name"], safe="")
                    ghlib.api(f"issues/{n}/labels/{name}", "DELETE")

    open_titles = {}
    for i in reversed(everything):
        if i["state"] == "open":
            open_titles[i["title"].strip()] = i["number"]
    there, made = apply_open(opens, open_titles, args.dry_run)
    closed_prs = apply_close_pr(close_prs, prs, pr_comments, args.dry_run, now_stamp())

    backlog = made + [after.get(i["number"], i) for i in everything]
    state = {i["number"]: i for i in backlog}
    apply_status(
        backlog,
        {n: [state.get(b["number"], b) for b in bs] for n, bs in all_links.items()},
        set(after) | set(there) | {i["number"] for i in made},
        {e["issue"] for e in entries if e.get("close")},
        closed_prs, args.dry_run)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--json", action="store_true")
    s.add_argument("--fix-status", action="store_true",
                   help="set the computed status:* labels of every WP (/qizzical only); "
                        "`apply` does this for the WPs that its plan touched")
    s.set_defaults(fn=cmd_snapshot)
    apply_help = ("apply the agreed plan, then set the status:* labels of the WPs that it "
                  "touched, as `snapshot --fix-status` does for every WP")
    a = sub.add_parser("apply", help=apply_help, description=apply_help)
    a.add_argument("plan")
    a.add_argument("--dry-run", action="store_true")
    a.set_defaults(fn=cmd_apply)
    k = sub.add_parser("links")
    k.add_argument("--apply", action="store_true")
    k.set_defaults(fn=cmd_links)
    l = sub.add_parser("labels")
    l.set_defaults(fn=cmd_labels)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
