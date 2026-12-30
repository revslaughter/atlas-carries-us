#!/usr/bin/env python3
"""Record a developer answer on GitHub in one call (.claude/skills/qizzical/docs/process.md
sections 3.4 and 6.4).

    .claude/skills/qizzical/scripts/approve.py PR --quote "<answer, word for word>" [--paths a,b] [--grant-only] [--glob] [--dry-run]
    .claude/skills/qizzical/scripts/approve.py --issue N --quote "<answer>" --paths a,b [--glob] [--dry-run]

1. Posts a PR comment that quotes the developer's answer. The comment holds
   no review marker. Without --grant-only its first line is
   `<!-- approval head=SHA -->`: on that head, it answers a delegate
   escalation, so `qizzical next` goes on to the merge.
2. Adds the label `human-approved` to the PR. This is the merge approval of
   process section 3.4 (gate 4). It also moves the WP that the PR closes from
   `status:escalated` to `status:in-review`, unless the latest L1 or L2
   verdict is `changes`: an approval does not answer that.
3. With --paths, records a scope grant on the issue that the PR closes (its
   one leading `Closes #N` line): it adds each path to the issue's "Owned
   files" section, and comments `Scope granted: <paths>. <reason>` on the
   issue, with the quote.

4. Re-runs the CI job `protected-paths` when it failed before the last scope
   grant on that issue: the job read the old Owned files, so it stays red
   without a re-run. When the re-run is not possible, the approval stays
   recorded, and `qizzical next` prints `rerun-guard`.

--grant-only (needs --paths) records the scope grant and the PR comment but
adds no label: use it when the answer grants a file but does not approve the
merge. --issue N records a grant-only scope grant on issue N when there is no
PR yet (section 6.4 rule 1: the implementer stopped before it opened one).

A path is relative to the repository root: no leading `/`, no `..` part, no
space or backtick. A glob character (`*`, `?`, `[`) is refused unless --glob
is given, because a glob grants a whole tree.

The orchestrator runs it in the same turn as the developer's answer, before
any other step. An empty quote is refused. Every check runs before the
first write, so a refusal changes nothing. --dry-run prints the writes and
makes none.

The writes are not atomic. When a write fails, the command stops, prints the
writes that are done and the ones that are not, and exits 1. Make the writes
that are not done by hand, or run the command again: a rerun is safe (the
label and the Owned files bullets are not added twice), apart from a second
quote comment.

Exit 0 when recorded, 1 when a write failed, 2 when refused. Needs python3 and an authenticated `gh`.
"""
import argparse
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claim  # noqa: E402
import ghlib  # noqa: E402

LABEL = "human-approved"
# owned.py reads a path as one backticked token with no space.
BAD_PATH = re.compile(r"[\s`]")
GLOB = re.compile(r"[*?\[]")


class Refused(Exception):
    """A check failed before any write."""


def clean_quote(quote):
    """The quote with outer blank space removed. An empty quote is refused."""
    q = (quote or "").strip()
    if not q:
        raise Refused("the quote is empty. Pass the developer's answer, word for word, with --quote.")
    return q


def split_paths(raw, allow_glob=False):
    """The paths of a comma-separated --paths value, in order, without repeats."""
    out = []
    for p in (raw or "").split(","):
        p = p.strip()
        if not p:
            continue
        if BAD_PATH.search(p):
            raise Refused(f"bad path {p!r}: a path holds no space and no backtick.")
        if p.startswith("/") or ".." in p.split("/"):
            raise Refused(f"bad path {p!r}: a path is relative to the repository root, "
                          "with no leading `/` and no `..` part.")
        if GLOB.search(p) and not allow_glob:
            raise Refused(f"bad path {p!r}: a glob grants a whole tree. Name the files, "
                          "or pass --glob if the developer granted the pattern.")
        if p not in out:
            out.append(p)
    if raw is not None and not out:
        raise Refused("--paths names no path.")
    return out


def blockquote(text):
    return "\n".join(("> " + ln) if ln.strip() else ">" for ln in text.splitlines())


def pr_comment(quote, paths=(), issue=None, label=True, sha=None):
    """The quote comment on the PR. With `label`, it is a merge approval: its
    first line is the marker of the head `sha` that `next` reads (ghlib.APPROVAL)."""
    head = "Developer approval" if label else "Developer scope grant (not a merge approval)"
    lines = [f"<!-- approval head={sha} -->"] if label and sha else []
    lines += [f"{head}, recorded with `qizzical approve`. The developer's answer, word for word:",
             "", blockquote(quote), ""]
    if label:
        lines.append(f"Label added: `{LABEL}`.")
    if paths:
        lines.append(f"Scope granted on #{issue}: " + ", ".join(f"`{p}`" for p in paths) + ".")
    return "\n".join(lines) + "\n"


def where(pr):
    return f"on PR #{pr}" if pr is not None else "before a PR"


def grant_comment(paths, pr, quote):
    """The scope grant comment on the issue. Its first line has the form that
    decisions.py reads: `Scope granted: <file>. <reason>`."""
    files = ", ".join(f"`{p}`" for p in paths)
    return (f"Scope granted: {files}. The developer granted it {where(pr)}, recorded with "
            f"`qizzical approve`. The developer's answer, word for word:\n\n{blockquote(quote)}\n")


OWNED_HEAD = re.compile(r"^#{2,3}\s+Owned files\s*$", re.M | re.I)
NEXT_HEAD = re.compile(r"^#{2,3}\s", re.M)


def add_owned(body, paths, pr):
    """(new body, paths added). Adds one bullet for each path that the Owned
    files section does not already name in backticks."""
    m = OWNED_HEAD.search(body or "")
    if not m:
        raise Refused("the issue has no 'Owned files' section, so the scope grant has nowhere to go.")
    start = m.end()
    nxt = NEXT_HEAD.search(body, start)
    end = nxt.start() if nxt else len(body)
    sect = body[start:end]
    added = [p for p in paths if f"`{p}`" not in sect]
    if not added:
        return body, []
    kept = sect.rstrip()
    new = "".join(f"\n- `{p}`: scope granted {where(pr)}." for p in added)
    tail = "\n\n" if nxt else "\n"
    return body[:start] + kept + new + tail + body[end:], added


def unescalate(pr, pr_num, read_issue, read_comments):
    """The writes that move each WP the PR closes out of `status:escalated`.
    None when the latest L1 or L2 verdict is `changes`: the question stays open."""
    escalated = []
    for n in ghlib.closing_lines(pr.get("body")):
        issue = read_issue(n) or {}
        have = [l["name"] for l in issue.get("labels", [])]
        if "status:escalated" in have:
            escalated.append((n, have))
    if not escalated:
        return []
    latest, _ = ghlib.verdicts(read_comments(pr_num))
    reviews = sorted((latest[k] for k in ("L1", "L2") if k in latest), key=lambda c: c["created_at"])
    if reviews and reviews[-1]["verdict"] == "changes":
        return []
    writes = []
    for n, have in escalated:
        add, drop = claim.label_ops(have, "status:in-review", "status:")
        if add:
            writes.append(("POST", f"issues/{n}/labels", {"labels": add}))
        writes += [("DELETE", f"issues/{n}/labels/{urllib.parse.quote(lab, safe='')}", None) for lab in drop]
    return writes


def plan(pr_num, quote, raw_paths, read_pr=None, read_issue=None, grant_only=False,
         issue_num=None, allow_glob=False, read_comments=None):
    """Check everything and return the list of writes: (method, path, body).
    Give either pr_num or issue_num (a grant before a PR exists). With
    grant_only, or with issue_num, no label is added.
    Raises Refused when a check fails. Makes no write."""
    quote = clean_quote(quote)
    if (pr_num is None) == (issue_num is None):
        raise Refused("give a PR number or --issue N, not both and not neither.")
    if issue_num is not None:
        grant_only = True
    if grant_only and raw_paths is None:
        raise Refused("--grant-only and --issue record a scope grant, so they need --paths.")
    paths = split_paths(raw_paths, allow_glob) if raw_paths is not None else []
    read_pr = read_pr or (lambda n: ghlib.api(f"pulls/{n}", missing_ok=True))
    read_issue = read_issue or (lambda n: ghlib.api(f"issues/{n}", missing_ok=True))
    read_comments = read_comments or (lambda n: ghlib.pages(f"issues/{n}/comments"))
    if pr_num is not None:
        pr = read_pr(pr_num)
        if not pr:
            raise Refused(f"PR #{pr_num} does not exist.")
        if paths:
            closes = ghlib.closing_lines(pr.get("body"))
            if len(closes) != 1:
                raise Refused(f"PR #{pr_num} must close exactly one issue (its leading `Closes #N` line) "
                              f"to record a scope grant; it closes {len(closes)}.")
            issue_num = closes[0]
    writes_after = []
    if paths:
        issue = read_issue(issue_num)
        if not issue or issue.get("pull_request"):
            raise Refused(f"issue #{issue_num} does not exist.")
        new_body, added = add_owned(issue.get("body") or "", paths, pr_num)
        if added:
            writes_after.append(("PATCH", f"issues/{issue_num}", {"body": new_body}))
        writes_after.append(("POST", f"issues/{issue_num}/comments",
                             {"body": grant_comment(paths, pr_num, quote)}))
    if pr_num is None:
        return writes_after
    writes = [("POST", f"issues/{pr_num}/comments",
               {"body": pr_comment(quote, paths, issue_num, label=not grant_only,
                                       sha=pr["head"]["sha"])})]
    if not grant_only:
        writes.append(("POST", f"issues/{pr_num}/labels", {"labels": [LABEL]}))
        writes += unescalate(pr, pr_num, read_issue, read_comments)
    return writes + writes_after


def rerun_guard(pr_num):
    """Step 4. Returns the line to print, or "" when there is nothing to do.
    The approval is on GitHub already, so a failure here is only reported."""
    try:
        pr = ghlib.api(f"pulls/{pr_num}")
        state, text = ghlib.rerun_stale_guard(pr["head"]["sha"], ghlib.closing_lines(pr.get("body")))
    except SystemExit as e:
        return f"guard not checked: {e}"
    return "" if state == "nothing" else text


def main(argv=None, write=None):
    ap = argparse.ArgumentParser(prog="qizzical approve", description=__doc__.split("\n\n")[0])
    ap.add_argument("pr", nargs="?", help="the PR number (omit it with --issue)")
    ap.add_argument("--issue", help="record a scope grant on this issue, when there is no PR yet")
    ap.add_argument("--quote", required=True, help="the developer's answer, word for word")
    ap.add_argument("--paths", help="comma-separated files the developer granted (scope grant)")
    ap.add_argument("--grant-only", action="store_true",
                    help="record the scope grant, but add no `human-approved` label")
    ap.add_argument("--glob", action="store_true", help="allow glob characters in --paths")
    ap.add_argument("--dry-run", action="store_true", help="print the writes, make none")
    a = ap.parse_args(argv)
    nums = {}
    for kind, raw in (("PR", a.pr), ("issue", a.issue)):
        if raw is None:
            continue
        m = re.fullmatch(r"#?(\d+)", raw.strip())
        if not m:
            print(f"qizzical approve: refused: {raw!r} is not {'a PR' if kind == 'PR' else 'an issue'} "
                  "number.", file=sys.stderr)
            return 2
        nums[kind] = int(m.group(1))
    try:
        writes = plan(nums.get("PR"), a.quote, a.paths, grant_only=a.grant_only,
                      issue_num=nums.get("issue"), allow_glob=a.glob)
    except Refused as e:
        print(f"qizzical approve: refused: {e}", file=sys.stderr)
        return 2
    write = write or (lambda method, path, body: ghlib.api(path, method, body))
    for i, (method, path, body) in enumerate(writes):
        if a.dry_run:
            print(f"would {method} {path}")
            continue
        try:
            write(method, path, body)
        except (SystemExit, Exception) as e:  # ghlib.api calls sys.exit on a failed call
            print(f"{method} {path}: FAILED: {e}", file=sys.stderr)
            for m2, p2, _ in writes[i + 1:]:
                print(f"{m2} {p2}: not done", file=sys.stderr)
            print("qizzical approve: stopped. The writes marked done are on GitHub. Make the others "
                  "by hand, or run the command again (it posts a second quote comment).", file=sys.stderr)
            return 1
        print(f"{method} {path}: done")
    target = f"PR #{nums['PR']}" if "PR" in nums else f"issue #{nums['issue']}"
    what = "scope grant" if (a.grant_only or "PR" not in nums) else "approval"
    print(f"{target}: {what} recorded" + (" (dry run)" if a.dry_run else ""))
    if "PR" in nums and not a.dry_run:
        text = rerun_guard(nums["PR"])
        if text:
            print(f"{target}: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
