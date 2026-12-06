#!/usr/bin/env python3
"""Mechanical checks of the layer-2 review (docs/agentic/process.md,
section 4.4). The L2 reviewer runs it and pastes the output.

    scripts/agentic/l2-precheck.py PR [--json]
    scripts/agentic/l2-precheck.py --issue N [--range BASE...HEAD] [--json]

The second form has no PR yet (an implementer's pre-push check). It checks
the owned files of a diff range against the body of issue N. The range
defaults to origin/main...HEAD. The other checks need a PR, so this mode
skips them.

It prints the findings of three checks:

    1. owned   - every changed file is in the issue's "Owned files". Prose
                 lines that name no path are printed for a reviewer to judge.
    2. overlap - no other open PR into the same base changes the same file
                 (section 5, rule 2).
    3. closes  - the body leads with `Closes #<own issue>` and closes
                 nothing else (docs/agentic/pull-requests.md, section 1).

The exit code is 0 with no finding and 1 with one or more. A finding is
evidence for the L2 review, not a verdict: the reviewer still judges it.

Needs python3, git, and an authenticated `gh`.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
from owned import check_owned, check_range  # noqa: E402

CLOSING = re.compile(r"\b(close[sd]?|fix(e[sd])?|resolve[sd]?)\b:?\s+#\d+", re.I)


# ---- 2. overlap ----------------------------------------------------------

def check_overlap(mine, others):
    """`mine` is a set of files; `others` is [(pr number, set of files)]."""
    findings = []
    for n, theirs in others:
        same = mine & theirs
        if same:
            findings.append(f"overlap: #{n} also changes {', '.join(sorted(same))}")
    return findings


# ---- 4. closing lines ----------------------------------------------------

def check_closes(title, body, issue_title_of):
    """`issue_title_of(n)` returns the title of issue n, or None."""
    lead = ghlib.closing_lines(body)
    rest = "\n".join((body or "").lstrip().splitlines()[len(lead):])
    findings = [f"closes: closing keyword outside the leading lines: {m.group(0)!r}"
                for m in CLOSING.finditer(rest)]
    tid = ghlib.title_id(title)
    if not tid:
        return findings
    if len(lead) != 1:
        findings.append(f"closes: a WP PR leads with exactly one Closes line; found {len(lead)}")
    for n in lead:
        it = issue_title_of(n) or ""
        if ghlib.title_id(it) != tid:
            findings.append(f"closes: #{n} is not the issue of {tid} ({it[:60]!r})")
    return findings


# ---- glue ----------------------------------------------------------------

def run(n):
    pr = ghlib.api(f"pulls/{n}")
    files = [e["filename"] for e in ghlib.pages(f"pulls/{n}/files")]
    lead = ghlib.closing_lines(pr["body"])
    issue = ghlib.api(f"issues/{lead[0]}") if lead else None

    findings, prose = [], []
    if issue:
        f, prose = check_owned(files, issue["body"])
        findings += f
    elif ghlib.title_id(pr["title"]):
        findings.append("owned: no leading Closes line, so no owned files to check")

    others = []
    for p in ghlib.pages(f"pulls?state=open&base={pr['base']['ref']}"):
        if p["number"] != n:
            others.append((p["number"], {e["filename"] for e in ghlib.pages(f"pulls/{p['number']}/files")}))
    findings += check_overlap(set(files), others)

    findings += check_closes(pr["title"], pr["body"],
                             lambda i: ghlib.api(f"issues/{i}").get("title"))
    return pr, findings, prose


def run_range(issue, rng):
    """The no-PR mode: issue number and a `base...head` range."""
    files = ghlib.git("diff", "--name-only", "--no-renames", rng).stdout.split()
    return check_range(files, ghlib.api(f"issues/{issue}")["body"] or "")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr", type=int, nargs="?")
    ap.add_argument("--issue", type=int, help="no PR: check the diff range against this issue")
    ap.add_argument("--range", default="origin/main...HEAD")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.issue:
        findings, prose = run_range(args.issue, args.range)
        for f in findings:
            print(f"  finding  {f}")
        for p in prose:
            print(f"  judge    owned files: {p}")
        print(f"l2-precheck: {len(findings)} finding(s), {len(prose)} line(s) to judge")
        sys.exit(1 if findings else 0)
    if not args.pr:
        ap.error("give PR, or --issue")
    pr, findings, prose = run(args.pr)
    if args.json:
        json.dump({"pr": args.pr, "head": pr["head"]["sha"], "findings": findings,
                   "judge": prose}, sys.stdout, indent=1)
        print()
    else:
        print(f"L2 precheck for #{args.pr} at {pr['head']['sha']}")
        for f in findings:
            print(f"  finding  {f}")
        for p in prose:
            print(f"  judge    owned files: {p}")
        print(f"l2-precheck: {len(findings)} finding(s), {len(prose)} line(s) to judge")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
