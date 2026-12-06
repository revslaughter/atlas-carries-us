#!/usr/bin/env python3
"""Write the mechanical parts of a WP pull request from the template.

    scripts/agentic/pr-body.py --issue N

Line 1 of the output is the PR title, `[WP-NN] <issue title>`. The body
follows, from `.github/pull_request_template.md`, with every section in its
order:

    - the first line `Closes #N` (and no other closing keyword);
    - "Summary", "Not met", and "Checks": a placeholder for the
      implementer.

The script opens no PR and writes no summary. It needs an authenticated `gh`
(through scripts/agentic/ghlib.py). Tests: scripts/agentic/test_pr_body.py.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402

TEMPLATE = os.path.join(HERE, "..", "..", ".github", "pull_request_template.md")
PLACEHOLDER = "<!-- TODO: the implementer writes this. -->"


def split_sections(template):
    """(head, [(heading line, body text), ...]) split at `## ` headings."""
    parts = re.split(r"^(## .*)$", template, flags=re.M)
    return parts[0], list(zip(parts[1::2], parts[2::2]))


def build(issue_number, issue_title, template):
    """Return (title, body). Pure: the caller reads the issue."""
    head, sections = split_sections(template)
    # The template's first line is `Closes #`; the rest of the head stays.
    head_lines = head.splitlines()
    head = "\n".join([f"Closes #{issue_number}"] + head_lines[1:]) + "\n\n"
    out = [head.rstrip("\n") + "\n\n"]
    for heading, body in sections:
        title = heading[3:].strip().lower()
        if title in ("summary", "not met", "checks"):
            keep = [ln for ln in body.strip("\n").splitlines() if ln.strip() and "<!--" in ln]
            body = "\n\n" + "\n".join(keep + [PLACEHOLDER, "", "- "]) + "\n\n"
        out.append(heading + body)
    return issue_title, "".join(out).rstrip("\n") + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--issue", type=int, required=True)
    args = ap.parse_args(argv)
    issue = ghlib.api(f"issues/{args.issue}")
    with open(TEMPLATE, encoding="utf-8") as f:
        template = f.read()
    title, body = build(args.issue, issue["title"], template)
    print(title)
    print(body, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
