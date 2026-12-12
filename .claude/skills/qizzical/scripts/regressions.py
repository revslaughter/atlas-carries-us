#!/usr/bin/env python3
"""Count the regressions that each merged PR caused.

    .claude/skills/qizzical/scripts/regressions.py --since DATE [--json]

Reads every issue created on or after DATE (YYYY-MM-DD), open or closed, and
finds each line `Regression of #N` (.claude/skills/qizzical/docs/process.md section 3.1).
The line stands alone, at the start of a line of the issue body; the text
"regression of #12" inside a sentence is no match. N must be a merged PR.
A line that names an issue, an open PR, or an unknown number gets a warning,
and the script goes on.

For each source PR it prints the PR, its WP, the labels `model:*`,
`effort:*`, and `needs-L2` of that WP, whether an L2 review ran on the PR,
and the issues that name it. Two totals follow: the regressions from WPs with
`needs-L2` and from WPs without it, each beside the count of merged WP PRs of
that class since DATE. It judges nothing: it counts.

--json prints the rows, the totals, and the warnings as one object.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import scrum  # noqa: E402

LINE = re.compile(r"^Regression of #(\d+)[ \t]*$", re.M)


def regression_lines(body):
    """The PR numbers of the `Regression of #N` lines of an issue body, in
    order, without repeats."""
    seen = []
    for m in LINE.finditer((body or "").replace("\r\n", "\n")):
        n = int(m.group(1))
        if n not in seen:
            seen.append(n)
    return seen


def wp_info(pr, issues):
    """The WP issue that a merged PR closed, as {"wp", "issue", "labels"}.
    The first closing line that names a WP issue wins."""
    for n in ghlib.closing_lines(pr.get("body")):
        issue = issues.get(n)
        if not issue:
            continue
        labels = {lb["name"] for lb in issue.get("labels", [])}
        if "wp" in labels:
            return {"wp": ghlib.title_id(issue["title"]), "issue": n, "labels": labels}
    return None


def l2_ran(comments):
    """True when a `review:L2` comment exists on the PR."""
    return "L2" in ghlib.verdicts(comments)[0]


def pick(labels, prefix):
    return sorted(lb for lb in labels if lb.startswith(prefix))


def collect(issues, merged, open_prs, since, comments_of):
    """The report: rows, totals, warnings. `issues` maps number to issue,
    `merged` is the list of merged PRs, `open_prs` the set of open PR numbers,
    `comments_of(n)` returns the comments of PR n."""
    merged_by = {p["number"]: p for p in merged}
    warnings, hits = [], {}
    for n in sorted(issues):
        issue = issues[n]
        if issue["created_at"][:10] < since:
            continue
        for src in regression_lines(issue.get("body")):
            if src in merged_by:
                hits.setdefault(src, []).append(n)
            elif src in open_prs:
                warnings.append(f"#{n}: Regression of #{src} names an open PR")
            elif src in issues:
                warnings.append(f"#{n}: Regression of #{src} names an issue, not a PR")
            else:
                warnings.append(f"#{n}: Regression of #{src} names an unknown number")
    rows = []
    for src in sorted(hits):
        pr = merged_by[src]
        info = wp_info(pr, issues)
        labels = info["labels"] if info else set()
        rows.append({
            "pr": src, "title": pr.get("title", ""),
            "wp": info["wp"] if info else None,
            "model": pick(labels, "model:"), "effort": pick(labels, "effort:"),
            "needs_L2": "needs-L2" in labels,
            "l2_ran": l2_ran(comments_of(src)),
            "issues": hits[src],
        })
    totals = {"needs_L2": {"regressions": 0, "merged_wp_prs": 0},
              "no_needs_L2": {"regressions": 0, "merged_wp_prs": 0}}
    for r in rows:
        totals["needs_L2" if r["needs_L2"] else "no_needs_L2"]["regressions"] += len(r["issues"])
    for pr in merged:
        if pr["merged_at"][:10] < since:
            continue
        info = wp_info(pr, issues)
        if info:
            totals["needs_L2" if "needs-L2" in info["labels"] else "no_needs_L2"]["merged_wp_prs"] += 1
    return {"since": since, "rows": rows, "totals": totals, "warnings": warnings}


def table(rep):
    lines = []
    for r in rep["rows"]:
        lbl = " ".join(r["model"] + r["effort"] + (["needs-L2"] if r["needs_L2"] else [])) or "-"
        lines.append(f"#{r['pr']} {r['wp'] or 'no WP'} [{lbl}] L2 ran: {'yes' if r['l2_ran'] else 'no'}"
                     " <- " + ", ".join(f"#{i}" for i in r["issues"]) + f"  {r['title'][:50]}")
    if not lines:
        lines.append("No regressions since " + rep["since"] + ".")
    t = rep["totals"]
    lines.append("")
    for key, name in (("needs_L2", "with needs-L2"), ("no_needs_L2", "without needs-L2")):
        lines.append(f"Regressions from WPs {name}: {t[key]['regressions']}"
                     f" (merged WP PRs of that class: {t[key]['merged_wp_prs']})")
    for w in rep["warnings"]:
        lines.append("warning: " + w)
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", required=True, help="issues created on or after this date (YYYY-MM-DD)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
        sys.exit("--since must be YYYY-MM-DD")
    issues = {i["number"]: i for i in scrum.fetch_issues()}
    merged = scrum.fetch_merged_prs()
    open_prs = {p["number"] for p in scrum.fetch_open_prs()}
    rep = collect(issues, merged, open_prs, a.since,
                  lambda n: ghlib.pages(f"issues/{n}/comments"))
    print(json.dumps(rep, indent=2) if a.json else table(rep))


if __name__ == "__main__":
    main()
