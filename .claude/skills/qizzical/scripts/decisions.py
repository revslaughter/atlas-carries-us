#!/usr/bin/env python3
"""List the decisions that the orchestrator made without the developer
(.claude/skills/qizzical/docs/process.md, section 9.2).

    .claude/skills/qizzical/scripts/decisions.py [--since DATE] [--json | --summary]

DATE is YYYY-MM-DD, or YYYY-MM-DDTHH:MM in UTC. The default is seven days
ago. The script reads every issue and PR comment created since DATE and
keeps each comment whose first line has one of these forms:

    Decision: <kind>. <what and why>      the general form (section 9.2)
    Decision: l2-change. Category: <substance|process>. <what and why>
                                          an L2 change; the category is read
    Scope granted: <file>. <reason>       section 6.4
    Scope denied: <file>. <reason>        section 6.4
    needs-L2 added: <source>: <reason>.   section 4.4.1
    Orchestrator note ...                 section 4.7, rule 6

It prints the decisions grouped by kind, oldest first, each with its issue
or PR and its link. An l2-change row shows its category (substance, process,
or unknown when it is missing or not one of those). --summary prints one line
of counts by kind, for the standup of /scrum; l2-change is split by category,
for example `l2-change: 3 (process 2, substance 1)`. --json carries a
`category` field, null for the other kinds. It judges nothing: the developer
reads the list in /qizzical scrum (or in /qizzical decisions alone) and turns
each disagreement into a rule (section 9.1).

Needs python3 and an authenticated `gh`.
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402

PATTERNS = [
    (re.compile(r"^Decision:\s*([a-z0-9-]+)\.\s*(.*)$", re.I), None),
    (re.compile(r"^Scope granted:\s*(.*)$"), "scope-grant"),
    (re.compile(r"^Scope denied:\s*(.*)$"), "scope-deny"),
    (re.compile(r"^needs-L2 added:\s*(.*)$"), "needs-l2"),
    (re.compile(r"^\**Orchestrator note\**[:.]?\s*(.*)$"), "note"),
]


CATEGORIES = ("substance", "process")
CATEGORY = re.compile(r"^Category:\s*([A-Za-z0-9-]+)(?=[.\s]|$)\.?\s*", re.I)


def parse(body):
    """(kind, text, category) for a decision comment, or None. Only the first
    line that is not blank counts. The category is None except for kind
    `l2-change`, where it is `substance`, `process`, or `unknown`."""
    first = next((ln.strip() for ln in (body or "").splitlines() if ln.strip()), "")
    for rx, kind in PATTERNS:
        m = rx.match(first)
        if m:
            if kind is None:
                kind, text = m.group(1).lower(), m.group(2).strip()
                if kind != "l2-change":
                    return kind, text, None
                cm = CATEGORY.match(text)
                if not cm:
                    return kind, text, "unknown"
                word = cm.group(1).lower()
                return kind, text[cm.end():].strip(), word if word in CATEGORIES else "unknown"
            return kind, m.group(1).strip(), None
    return None


def number_of(comment):
    """The issue or PR number from the comment's `issue_url`."""
    return int(comment["issue_url"].rstrip("/").rsplit("/", 1)[1])


def collect(comments, since):
    """The decisions of the comments created at or after `since`, oldest first."""
    out = []
    for c in sorted(comments, key=lambda c: c["created_at"]):
        if c["created_at"] < since:
            continue
        hit = parse(c.get("body"))
        if hit:
            out.append({"kind": hit[0], "text": hit[1], "category": hit[2], "number": number_of(c),
                        "at": c["created_at"], "url": c.get("html_url", "")})
    return out


def report(decisions):
    """The text report: one block for each kind, one line for each decision."""
    if not decisions:
        return "no decisions"
    lines = []
    for kind in sorted({d["kind"] for d in decisions}):
        rows = [d for d in decisions if d["kind"] == kind]
        lines.append(f"## {kind} ({len(rows)})")
        for d in rows:
            tag = f" [{d['category']}]" if d.get("category") else ""
            lines.append(f"- {d['at'][:10]} #{d['number']}{tag}: {d['text']} {d['url']}")
        lines.append("")
    return "\n".join(lines).rstrip()


def summary(decisions):
    """One line: the total, then the count of each kind, most first. An
    l2-change count is split by category."""
    counts = {}
    cats = {}
    for d in decisions:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
        if d.get("category"):
            c = cats.setdefault(d["kind"], {})
            c[d["category"]] = c.get(d["category"], 0) + 1
    if not counts:
        return "Decisions: none recorded"

    def part(k, n):
        if k not in cats:
            return f"{k} {n}"
        split = ", ".join(f"{c} {m}" for c, m in sorted(cats[k].items(), key=lambda x: (-x[1], x[0])))
        return f"{k}: {n} ({split})"
    parts = ", ".join(part(k, n) for k, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])))
    return f"Decisions: {len(decisions)} ({parts})"


def since_arg(text):
    """The `--since` value as an ISO time in UTC, as GitHub writes it."""
    if text is None:
        day = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)
        return day.strftime("%Y-%m-%dT%H:%M:%SZ")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text + "T00:00:00Z"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", text):
        return text + ":00Z"
    sys.exit(f"--since {text}: use YYYY-MM-DD or YYYY-MM-DDTHH:MM")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true")
    mode.add_argument("--summary", action="store_true", help="one line of counts, for the standup")
    args = ap.parse_args()
    since = since_arg(args.since)
    comments = ghlib.pages(f"issues/comments?since={since}&sort=created&direction=asc")
    found = collect(comments, since)
    if args.json:
        json.dump(found, sys.stdout, indent=1)
        print()
    elif args.summary:
        print(summary(found))
    else:
        print(f"Decisions since {since}: {len(found)}\n")
        print(report(found))


if __name__ == "__main__":
    main()
