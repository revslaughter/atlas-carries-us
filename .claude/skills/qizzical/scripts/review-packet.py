#!/usr/bin/env python3
"""Review packet for the L1 reviewer (.claude/agents/pr-reviewer.md).

    .claude/skills/qizzical/scripts/review-packet.py PR

Prints, in one command, what L1 may read and nothing else:

    1. the PR title, body, and diff
    2. the issue of the leading `Closes #N` line, with its comments
    3. the files that the PR changes
    4. the CI state of the head commit

It prints no other PR, no other issue, no review comment, and no git log. It
makes no check and gives no verdict: the reviewer judges.

Needs python3 and an authenticated `gh`. SCRUM_REPO sets the repository, as
for .claude/skills/qizzical/scripts/ghlib.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402

LABELS = {
    "green": "green",
    "red": "red",
    "pending": "pending",
    "out-of-minutes": "not run (out of minutes)",
    "none": "pending (no check runs on the head commit yet)",
}


def ci_text(state, detail):
    """One line for the CI part, as item 8 of pr-reviewer.md needs."""
    label = LABELS.get(state, state)
    return f"CI: {label}" + (f" - {detail}" if detail and state != "out-of-minutes" else "")


def render(pr, diff, issue, comments, files, ci):
    """The packet as text. `issue` is None when the body has no closing line."""
    out = ["## 1. Pull request", f"Title: {pr['title']}", "", "Body:",
           pr.get("body") or "(empty)", "", "Diff:", diff.rstrip("\n"), ""]
    out.append("## 2. Issue")
    if issue is None:
        out.append("(the PR body has no leading `Closes #N` line)")
    else:
        out += [f"#{issue['number']} {issue['title']}", "", issue.get("body") or "(empty)"]
        for c in comments:
            out += ["", f"--- comment by {c['user']['login']} ---", c.get("body") or ""]
    out += ["", "## 3. Changed files at the PR head"]
    out += [f"- {f}" for f in files] or ["(none)"]
    out += ["", "## 4. CI on the head commit", ci_text(*ci)]
    return "\n".join(out) + "\n"


def collect(n):
    pr = ghlib.api(f"pulls/{n}")
    head = pr["head"]["sha"]
    diff = ghlib.gh("api", f"repos/{ghlib.REPO}/pulls/{n}",
                    "-H", "Accept: application/vnd.github.diff")
    nums = ghlib.closing_lines(pr["body"])
    issue, comments = None, []
    if nums:
        issue = ghlib.api(f"issues/{nums[0]}")
        comments = ghlib.pages(f"issues/{nums[0]}/comments")
    files = [f["filename"] for f in ghlib.pages(f"pulls/{n}/files")]
    runs = ghlib.api(f"commits/{head}/check-runs?per_page=100")["check_runs"]
    notes = []
    for r in runs:
        if r["conclusion"] not in ghlib.GREEN and r["output"].get("annotations_count"):
            notes += [a.get("message", "") for a in
                      ghlib.api(f"check-runs/{r['id']}/annotations")]
    return pr, diff, issue, comments, files, ghlib.ci_state(runs, notes)


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit("usage: review-packet.py PR")
    pr, diff, issue, comments, files, ci = collect(int(sys.argv[1]))
    sys.stdout.write(render(pr, diff, issue, comments, files, ci))


if __name__ == "__main__":
    main()
