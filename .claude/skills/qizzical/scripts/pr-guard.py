#!/usr/bin/env python3
"""Path and test guard for every pull request. CI runs it in the job
`protected-paths` (.github/workflows/agentic.yml), from the base
commit, so a PR cannot change the guard or the settings that check it.

    .claude/skills/qizzical/scripts/pr-guard.py --pr N              (local: reads GitHub)
    .claude/skills/qizzical/scripts/pr-guard.py --base SHA --head SHA --base-ref REF --head-ref REF
                                                    (CI: PR_BODY and PR_TITLE in the env)

Six rules. The patterns come from .qizzical/agentic.json (config.py). Rules
4 and 5 belong to story-first epics (process section 8). They do nothing
until the settings `epic_protected` and `testgate_file` name something.

    1. owned    On a WP PR (the leading `Closes #N` names a `wp` issue), a
                test file (`test_files`) changes only when the issue's
                "Owned files" lists it, lists the file it tests, or names
                tests and the PR changes the file it tests. A test file that
                the PR adds is free (process section 6.4). A `protected`
                file changes only when the section lists it by path. A file
                of `epic_protected` counts as a test file here. On a PR into
                an `epic/*` branch, a new test file of `epic_protected` is
                not free: there the tests are the spec.
    2. skip     No added line in a test file adds a test skip (`skips`),
                unless the issue body names that line's call. A line that
                holds the `testgate_skip` text (the gate's own skip,
                section 8.3) passes.
    3. contract On a PR that closes an issue, a change to a `contract` file
                needs the label `contract` on that issue (section 6.3).
    4. epic     On a PR into an `epic/*` branch, only a `test/*` branch
                changes a file of `epic_protected` (section 8.4).
    5. testgate On a WP PR, the diff adds to the `testgate_file` only the WP
                ID of the PR title (`[ID] title`), and removes no ID, unless
                the issue body names that ID (section 8.3). The title comes
                from --pr, --title, or PR_TITLE. With none, the added-ID
                half cannot run and is skipped.
    6. bytecode On every PR, WP or not, an `epic/*` branch included, the
                diff adds or changes no path that ends in `.pyc` or holds a
                `__pycache__/` part. A deletion passes. The message names
                each path and the fix: `git rm --cached <path>`.

A PR that closes no issue skips rule 3. A PR that closes no WP issue (a
fix, a docs PR, Dependabot) skips rules 1 and 5: the developer merges
those. A PR from an `epic/*` branch into `main` skips every rule: each of
its commits passed the guard on its PR into the epic, and the developer
merges the epic (section 8.6), except for rule 6, which holds on every PR.

The exit code is 0 when every rule holds and
1 when one fails.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import owned  # noqa: E402
from config import SETTINGS  # noqa: E402

NEVER = r"(?!)"
PROTECTED = re.compile("|".join(SETTINGS["protected"]) or NEVER)
SKIP = re.compile("|".join(f"(?:{p})" for p in SETTINGS["skips"]) or NEVER)
CONTRACT = re.compile("|".join(SETTINGS["contract"]) or NEVER)
EPIC_PROTECTED = re.compile("|".join(f"(?:{p})" for p in SETTINGS["epic_protected"]) or NEVER)
TEST_FILE = owned.TEST_FILE
GATE_FILE = SETTINGS["testgate_file"]
GATE_SKIP = SETTINGS["testgate_skip"]
TITLE_ID = re.compile(r"^\s*\[([^\]]+)\]")


def judges(path):
    """True when rule 1 judges this file on a WP PR. l2-precheck.py leaves
    these files to the guard and checks the rest."""
    return any(p.search(path) for p in (PROTECTED, TEST_FILE, EPIC_PROTECTED))


def parse_diff(text):
    """{path: {"added": [lines], "removed": [lines]}} from `git diff -U0`."""
    files, cur, pending_old = {}, None, None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            cur = None
        elif line.startswith("--- "):
            old = line[4:]
            pending_old = None if old == "/dev/null" else old[2:]
        elif line.startswith("+++ "):
            new = line[4:]
            cur = new[2:] if new != "/dev/null" else pending_old
            files.setdefault(cur, {"added": [], "removed": []})
        elif cur and line.startswith("+"):
            files[cur]["added"].append(line[1:])
        elif cur and line.startswith("-"):
            files[cur]["removed"].append(line[1:])
    return files


def rule_owned(files, issue_body, new=(), epic=False):
    """Rule 1. `new` are the files that the PR adds, and `epic` says that the
    PR goes into an epic branch. A moved test is no way around the rule: its
    old path counts as deleted."""
    text = ghlib.section(issue_body, "Owned files") or ""
    patterns, _, tests = owned.parse(text)
    out = []
    for f in sorted(files):
        if PROTECTED.search(f):
            if not any(owned.match(f, p) for p in patterns if "/" in p):
                out.append(f"owned: {f} changes, but the WP does not list it by path")
        elif TEST_FILE.search(f) or EPIC_PROTECTED.search(f):
            if f in new and TEST_FILE.search(f) and not (epic and EPIC_PROTECTED.search(f)):
                continue
            if owned.owns(f, patterns, tests):
                continue
            twin = owned.partner(f)
            if tests and twin in files:
                continue
            out.append(f"owned: test file {f} changes, but the WP does not own it")
    return out


def rule_skip(diff, issue_body):
    out = []
    for f, d in sorted(diff.items()):
        if not TEST_FILE.search(f or ""):
            continue
        for line in d["added"]:
            m = SKIP.search(line)
            if GATE_SKIP and GATE_SKIP in line:
                continue
            if m and m.group(0).rstrip("(") not in (issue_body or ""):
                out.append(f"skip: {f} adds a test skip: {line.strip()[:80]}")
    return out


def rule_contract(files, issue_labels):
    """Rule 3: a contract file changes only under an issue with `contract`."""
    if "contract" in issue_labels:
        return []
    return [f"contract: {f} is a contract file, and the issue has no `contract` label "
            "(section 6.3)" for f in sorted(files) if CONTRACT.search(f or "")]


def rule_epic(files, base_ref, head_ref):
    """Rule 4: on a PR into an epic branch, only a test branch changes an
    `epic_protected` file."""
    if not base_ref.startswith("epic/") or head_ref.startswith("test/"):
        return []
    return [f"epic: only a test/* branch may change {f} on a PR into {base_ref}"
            for f in sorted(files) if EPIC_PROTECTED.search(f or "")]


def gate_ids(lines):
    """WP IDs in gate file lines: "#" starts a comment, one ID a line."""
    return {i for line in lines if (i := line.split("#", 1)[0].strip())}


def rule_testgate(diff, issue_body, title):
    """Rule 5: a WP PR adds its own ID to the gate file, and no other."""
    d = diff.get(GATE_FILE) if GATE_FILE else None
    if d is None:
        return []
    body = issue_body or ""
    added, removed = gate_ids(d["added"]), gate_ids(d["removed"])
    out = [f"testgate: {GATE_FILE} drops {i}, and the issue does not name it"
           for i in sorted(removed - added) if i not in body]
    m = TITLE_ID.match(title or "")
    if m:
        out += [f"testgate: {GATE_FILE} adds {i}, but the PR title names {m.group(1)}"
                for i in sorted(added - removed) if i != m.group(1)]
    return out


def rule_bytecode(files, deleted=()):
    """Rule 6: no Python bytecode path is added or changed."""
    return [f"bytecode: {f} is Python bytecode; run `git rm --cached {f}`"
            for f in sorted(files)
            if f and f not in deleted and (f.endswith(".pyc") or "__pycache__" in f.split("/"))]


def check(diff, wp_body, issue_labels=None, base_ref="", head_ref="", title=None, deleted=(), new=()):
    """All findings. `wp_body` is the body of the WP issue, or None.
    `issue_labels` are the labels of the issue that the PR closes, or None
    when it closes none. `base_ref` and `head_ref` are the branch names,
    and `title` is the PR title. `deleted` and `new` are the files that the
    PR deletes and adds."""
    files = set(diff)
    if head_ref.startswith("epic/") and base_ref == "main":
        return rule_bytecode(files, deleted)
    out = rule_bytecode(files, deleted)
    out += rule_epic(files, base_ref, head_ref)
    if wp_body is not None:
        out += rule_owned(files, wp_body, new, base_ref.startswith("epic/"))
        out += rule_testgate(diff, wp_body, title)
    out += rule_skip(diff, wp_body)
    if issue_labels is not None:
        out += rule_contract(files, issue_labels)
    return out


def closed_issue(body):
    """(WP issue body or None, issue labels or None) of the issue in the
    leading Closes line. Both are None when the PR closes no issue."""
    lead = ghlib.closing_lines(body)
    if not lead:
        return None, None
    issue = ghlib.api(f"issues/{lead[0]}")
    labels = {l["name"] for l in issue["labels"]}
    if "wp" not in labels:
        return None, labels
    return issue.get("body") or "", labels


def examine(base, head, base_ref, head_ref, body, title=None):
    """(changed files, findings, True for a WP PR) of the range base...head.
    `body` is the PR body: its leading Closes line names the issue."""
    # --no-renames: a moved file reads as a delete and an add, so the old
    # path of a protected file still counts.
    rng = f"{base}...{head}"

    def names(*flags):
        return ghlib.git("diff", "--name-only", "--no-renames", *flags, rng).stdout.splitlines()

    diff = parse_diff(ghlib.git("diff", "-U0", "--no-color", "--no-renames", rng).stdout)
    for f in names():
        diff.setdefault(f, {"added": [], "removed": []})
    wp_body, issue_labels = closed_issue(body)
    findings = check(diff, wp_body, issue_labels, base_ref, head_ref, title,
                     set(names("--diff-filter=D")), set(names("--diff-filter=A")))
    return diff, findings, wp_body is not None


def examine_pr(pr):
    """`examine` for a pull request (the REST object)."""
    ghlib.git("fetch", "-q", "origin", pr["base"]["ref"], f"pull/{pr['number']}/head")
    return examine(pr["base"]["sha"], pr["head"]["sha"], pr["base"]["ref"], pr["head"]["ref"],
                   pr["body"], pr["title"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pr", type=int)
    ap.add_argument("--base")
    ap.add_argument("--head")
    ap.add_argument("--base-ref")
    ap.add_argument("--head-ref")
    ap.add_argument("--title", help="the PR title (default: PR_TITLE, or the PR itself)")
    args = ap.parse_args()

    if args.pr:
        diff, findings, is_wp = examine_pr(ghlib.api(f"pulls/{args.pr}"))
    elif args.base and args.head and args.base_ref is not None and args.head_ref is not None:
        diff, findings, is_wp = examine(args.base, args.head, args.base_ref, args.head_ref,
                                        os.environ.get("PR_BODY", ""), args.title or os.environ.get("PR_TITLE"))
    else:
        ap.error("give --pr, or all of --base, --head, --base-ref, --head-ref")
    if not is_wp:
        print("Not a WP PR: the owned-files rule does not apply.")
    for f in findings:
        print(f"::error::{f}" if os.environ.get("GITHUB_ACTIONS") else f"FAIL {f}")
    print(f"pr-guard: {'PASS' if not findings else 'FAIL'} ({len(diff)} files)")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
