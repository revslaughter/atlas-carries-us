#!/usr/bin/env python3
"""The mechanical steps of the adversarial audit (.claude/skills/qizzical/docs/adversarial-review.md).

    .claude/skills/qizzical/scripts/audit.py lenses [--json] [--file PATH]
    .claude/skills/qizzical/scripts/audit.py labels
    .claude/skills/qizzical/scripts/audit.py dedupe REPORTS... [--json OUT]
    .claude/skills/qizzical/scripts/audit.py file FILES... [--dry-run] [--offline]
    .claude/skills/qizzical/scripts/audit.py fixed ISSUE... [--dry-run]
    .claude/skills/qizzical/scripts/audit.py freeze open NAME [--dry-run]
    .claude/skills/qizzical/scripts/audit.py freeze close NAME [--dry-run]
    .claude/skills/qizzical/scripts/audit.py freeze status

`lenses` reads the lens file (.qizzical/audit-lenses.md), checks it, and
prints each lens with its auditor model and the model of its verifier. It
exits 1 and names each fault when the file breaks its rules. It also warns
about each main file (a path in backticks) that does not exist in this
checkout: the file then does not fit the project. It also adds the lenses of
the `audit-lenses` hooks (docs/hooks.md), numbered after those of the file,
unless --file names a file. `labels` creates the audit
labels that do not exist, one `audit:lens-N` for each lens.

A report holds one machine-readable block per finding (section 6.1 of the
review document): a fence of four backticks with the word `finding`, then
`key: value` lines. A value continues on the following indented lines. The
lens of a finding from a sweep auditor reads `sweep`, and its ID `F-sweep-N`.

`dedupe` merges findings with the same location and root cause, keeps the one
with the best reproduction, and prints the merged findings and the pairs it
merged. `file` files one issue per finding, once: a rerun skips every
`F-<lens>-<n>` that has an issue already. FILES are report files, or the JSON
that `dedupe --json` wrote. `fixed` labels a finding `audit:fixed` and closes
it. Severity, verdicts, and triage stay with the audit lead.

`freeze` holds the merge freeze of an audit (step 0 of the review document).
`open NAME` files the issue `[Audit] NAME merge freeze` with the label
`audit:freeze`, once: a second `open` finds the issue and does nothing. While
an open issue has the label, `merge-gate.py` fails every PR, `scrum.py
snapshot` names it, and `orchestrate-next.py` starts no WP. `close NAME`
closes the issue and exits 1 when no open freeze has that name (a misspelled
name must not leave the freeze open). `status` lists the open freezes. A
script cannot stop a merge that a person makes on github.com.
Tests: .claude/skills/qizzical/scripts/test_audit.py (no network).
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402
import hooks  # noqa: E402
from config import ROOT, STATE  # noqa: E402

LENS_FILE = os.path.join(STATE, "audit-lenses.md")
SEVERITIES = ("critical", "high", "medium", "low", "info")
REQUIRED = ("id", "lens", "severity", "location", "claim", "reproduction")
FENCE_OPEN = re.compile(r"^(`{4,})finding\s*$")
KEY = re.compile(r"^([a-z_]+):\s?(.*)$")
PLACE = re.compile(r"^(.*?)(?::(\d+)(?:-\d+)?)?$")
ID = re.compile(r"^F-(\w+)-(\d+)$")
DUP_LINES = 5  # two locations this close in one file may be the same defect
DUP_SIMILARITY = 0.4  # word overlap of two claims (Jaccard)

# Haiku never audits (process section 4.8). The verifier runs on the other
# model, so the two do not share blind spots (review document, section 2).
MODELS = ("sonnet", "opus")
VERIFIER = {"opus": "sonnet", "sonnet": "opus"}
BRIEF = re.compile(r"^###\s+Lens\s+(\d+)\s*[—–-]\s*(.+?)\s*$")
QUESTION = re.compile(r"^\d+\.\s+\S")
PATHS = re.compile(r"`([^`]+)`")


# ---- the lens file ---------------------------------------------------------

def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_lenses(text):
    """The lenses of the lens file, in number order: a list of dicts with
    n, name, goal, files (the paths in backticks), model, verifier, and
    questions. Raises ValueError that names each fault."""
    errors, rows, briefs = [], {}, {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("|") and cells(line)[0] == "#" and not rows:
            i += 2  # the header and its rule
            while i < len(lines) and lines[i].startswith("|"):
                row_error = add_row(rows, cells(lines[i]), i + 1)
                if row_error:
                    errors.append(row_error)
                i += 1
            continue
        m = BRIEF.match(line)
        if m:
            n = int(m.group(1))
            if n in briefs:
                errors.append(f"line {i + 1}: two briefs for lens {n}")
            questions = []
            i += 1
            while i < len(lines) and not lines[i].startswith("#"):
                if QUESTION.match(lines[i]):
                    questions.append(lines[i].split(None, 1)[1].strip())
                elif questions and lines[i].startswith((" ", "\t")) and lines[i].strip():
                    questions[-1] += " " + lines[i].strip()
                i += 1
            briefs[n] = (m.group(2), questions)
            continue
        i += 1
    if not rows:
        errors.append("no lens table (a table whose first column is #)")
    for n in sorted(rows):
        if n not in briefs:
            errors.append(f"lens {n} has a row and no brief (### Lens {n} — name)")
        elif not briefs[n][1]:
            errors.append(f"lens {n} has a brief with no numbered question")
    for n in sorted(set(briefs) - set(rows)):
        errors.append(f"lens {n} has a brief and no row in the table")
    if errors:
        raise ValueError("\n".join(errors))
    out = []
    for n in sorted(rows):
        r = dict(rows[n])
        r["questions"] = briefs[n][1]
        out.append(r)
    return out


def add_row(rows, c, line_no):
    """Add one table row to `rows`. Returns an error text, or None."""
    if len(c) != 5:
        return f"line {line_no}: a lens row has 5 cells, not {len(c)}"
    num, name, goal, files, model = c
    if not num.isdigit():
        return f"line {line_no}: the lens number {num!r} is not a number"
    n = int(num)
    if n in rows:
        return f"line {line_no}: lens {n} appears twice"
    if not name or not goal:
        return f"line {line_no}: lens {n} needs a name and a goal"
    if model not in MODELS:
        return f"line {line_no}: lens {n} has the model {model!r}; use {' or '.join(MODELS)}"
    rows[n] = {"n": n, "name": name, "goal": goal, "files": PATHS.findall(files),
               "model": model, "verifier": VERIFIER[model]}
    return None


def missing_paths(lens, root=ROOT):
    """The main files of a lens that do not exist under `root`."""
    out = []
    for p in lens["files"]:
        full = os.path.join(root, p)
        found = bool(glob.glob(full, recursive=True)) if glob.has_magic(p) else os.path.exists(full)
        if not found:
            out.append(p)
    return out


def hook_lenses(first_number, tag="", root=None, state=None):
    """([lens dict], [warning text]) from the `audit-lenses` hooks (docs/hooks.md).
    The lenses are numbered from `first_number`. A lens that breaks the rules of
    the lens file (a name, a goal, a model of `MODELS`, at least one question)
    is dropped with a warning."""
    root = root or hooks.git_root()
    commit = ghlib.git("rev-parse", "HEAD", cwd=root, check=False).stdout.strip()
    raw, warnings = hooks.audit_lenses({"tag": tag, "commit": commit}, root, state)
    out, n = [], first_number
    for i, lens in enumerate(raw, 1):
        name, goal, model = (str(lens.get(k) or "").strip() for k in ("name", "goal", "model"))
        questions = [str(q).strip() for q in lens.get("questions") or [] if str(q).strip()]
        files = [str(f).strip().strip("`") for f in lens.get("files") or [] if str(f).strip()]
        why = ("has no name" if not name else "has no goal" if not goal
               else f"has the model {model!r}; use {' or '.join(MODELS)}" if model not in MODELS
               else "has no question" if not questions else "")
        if why:
            warnings.append(f"hook lens {i} {why}, so it was dropped")
            continue
        out.append({"n": n, "name": name, "goal": goal, "files": files, "model": model,
                    "verifier": VERIFIER[model], "questions": questions, "source": "hook"})
        n += 1
    return out, warnings


def load_lenses(path=None, tag="", warn=None):
    """The lenses of the lens file, then those of the `audit-lenses` hooks.
    With `path` (--file), the file only. `warn(text)` receives each hook
    warning (default: standard error)."""
    lenses = load_lens_file(path)
    if path is None:
        extra, warnings = hook_lenses(max([x["n"] for x in lenses] or [0]) + 1, tag)
        for w in warnings:
            (warn or (lambda s: print(f"audit: warning: {s}", file=sys.stderr)))(w)
        lenses += extra
    return lenses


def load_lens_file(path=None):
    path = path or LENS_FILE
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        raise ValueError(f"cannot read the lens file: {e}")
    try:
        return parse_lenses(text)
    except ValueError as e:
        raise ValueError(f"{path}:\n{e}")


# ---- the labels ------------------------------------------------------------

FREEZE_LABEL_DEF = (ghlib.FREEZE_LABEL, "b60205",
                    "An audit holds the merge freeze: the merge gate fails every PR")


def audit_labels(lenses):
    """[(name, color, description)] of the labels of review document, 6.4."""
    out = [("audit", "5319e7", "An audit issue: the epic, the ledger, a finding, or a fix")]
    out += [(f"audit:lens-{lens['n']}", "ededed", f"Found by lens {lens['n']}: {lens['name']}")
            for lens in lenses]
    out.append(("audit:lens-sweep", "ededed", "Found by a sweep auditor"))
    out.append(FREEZE_LABEL_DEF)
    out += [("sev:critical", "b60205", "Judged severity: critical"),
            ("sev:high", "d93f0b", "Judged severity: high"),
            ("sev:medium", "fbca04", "Judged severity: medium"),
            ("sev:low", "c2e0c6", "Judged severity: low"),
            ("audit:confirmed", "0e8a16", "A verifier reproduced the finding"),
            ("audit:plausible", "bfd4f2", "A verifier found no guard, and ran no reproduction"),
            ("audit:accepted-risk", "d4c5f9", "The developer accepted the finding"),
            ("audit:fixed", "0e8a16", "The fix WP merged with the regression test"),
            ("audit:fix", "5319e7", "A fix WP of an audit finding")]
    return out


# ---- the findings ----------------------------------------------------------

def parse_reports(text, source="<text>"):
    """The findings of one report, in order. Raises ValueError on a bad block."""
    findings, block, fence = [], None, None
    for n, line in enumerate(text.splitlines(), 1):
        if block is None:
            m = FENCE_OPEN.match(line)
            if m:
                block, fence = [], m.group(1)
            continue
        if line.strip() == fence:
            findings.append(parse_block(block, f"{source}:{n}"))
            block = None
        else:
            block.append(line)
    if block is not None:
        raise ValueError(f"{source}: finding block is not closed")
    return findings


def parse_block(lines, where):
    f, key = {}, None
    for line in lines:
        m = KEY.match(line)
        if m and not line.startswith((" ", "\t")):
            key = m.group(1)
            f[key] = m.group(2)
        elif key is not None:
            f[key] += "\n" + (line[2:] if line.startswith("  ") else line)
        elif line.strip():
            raise ValueError(f"{where}: text before the first key")
    f = {k: v.strip().lstrip("|").strip() if v.strip().startswith("|") else v.strip()
         for k, v in f.items()}
    missing = [k for k in REQUIRED if not f.get(k)]
    if missing:
        raise ValueError(f"{where}: missing {', '.join(missing)}")
    if f["severity"] not in SEVERITIES:
        raise ValueError(f"{where}: severity {f['severity']!r} is not one of {SEVERITIES}")
    if not ID.match(f["id"]):
        raise ValueError(f"{where}: id {f['id']!r} is not F-<lens>-<n>")
    return f


def where(finding):
    """(path, line or None) of the first location. A path may hold hyphens,
    and a location may name a range (`a.py:40-50`) or more places."""
    first = finding["location"].splitlines()[0].strip()
    token = re.split(r"[,\s]", first, maxsplit=1)[0]
    m = PLACE.match(token)
    return m.group(1), int(m.group(2)) if m.group(2) else None


def words(text):
    return set(re.findall(r"[a-z0-9_]{3,}", text.lower()))


def same_defect(a, b):
    pa, la = where(a)
    pb, lb = where(b)
    if pa != pb:
        return False
    if la is not None and lb is not None and abs(la - lb) > DUP_LINES:
        return False
    wa, wb = words(a["claim"]), words(b["claim"])
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= DUP_SIMILARITY


def rank(f):
    """Higher is better: the longer reproduction, then the higher severity."""
    return (len(f["reproduction"]), -SEVERITIES.index(f["severity"]))


def dedupe(findings):
    """(kept findings, [(kept id, dropped id), ...]). Input order is kept."""
    kept, pairs = [], []
    for f in findings:
        for i, k in enumerate(kept):
            if same_defect(k, f):
                winner, loser = (f, k) if rank(f) > rank(k) else (k, f)
                # Keep the ids that either side merged before, as well as the loser's own.
                ids = [i for part in (winner.get("also"), loser.get("also")) if part
                       for i in part.split(", ")] + [loser["id"]]
                also = ", ".join(dict.fromkeys(ids))
                kept[i] = dict(winner, also=also)
                pairs.append((winner["id"], loser["id"]))
                break
        else:
            kept.append(dict(f))
    return kept, pairs


def load(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.endswith(".json"):
        return json.loads(text)
    return parse_reports(text, path)


def issue_title(f):
    return f"[Audit] {f['id']}: {f['claim'].splitlines()[0]}"


def labels(f):
    out = ["audit", f"audit:lens-{ID.match(f['id']).group(1)}", f"sev:{f['severity']}"]
    if f.get("verdict") in ("confirmed", "plausible"):
        out.append(f"audit:{f['verdict']}")
    return out


def issue_body(f):
    parts = [f"### {f['id']}: {f['claim']}", f"- Location: {f['location']}",
             f"- Lens: {f['lens']}", f"- Severity (proposed): {f['severity']}"]
    for key, name in (("attack", "Attack"), ("result", "Result at the tag"),
                      ("expected", "Expected"), ("fix_idea", "Fix idea")):
        if f.get(key):
            parts.append(f"- {name}: {f[key]}")
    parts.append(f"\nReproduction:\n\n```\n{f['reproduction']}\n```")
    if f.get("also"):
        parts.append(f"\nAlso reported as: {f['also']}")
    if f.get("verdict"):
        parts.append(f"\nVerifier verdict: {f['verdict']}")
    return "\n".join(parts)


def filed_ids(titles):
    """The finding IDs that an issue title already names."""
    found = (re.match(r"\[Audit\] (F-\w+-\d+):", t) for t in titles)
    return {m.group(1) for m in found if m}


def file_findings(findings, existing_titles, create, dry_run):
    """Create one issue per new finding. `create(title, body, labels)` files it.
    Returns (filed titles, skipped ids)."""
    seen, filed, skipped = filed_ids(existing_titles), [], []
    for f in findings:
        if f["id"] in seen:
            skipped.append(f["id"])
            continue
        seen.add(f["id"])
        title = issue_title(f)
        print(f"{'would file' if dry_run else 'file'}: {title}  [{', '.join(labels(f))}]")
        if not dry_run:
            create(title, issue_body(f), labels(f))
        filed.append(title)
    return filed, skipped


def gh_titles():
    return [i["title"] for i in ghlib.pages("issues?state=all&labels=audit")
            if "pull_request" not in i]


def gh_create(title, body, lbls):
    ghlib.api("issues", "POST", {"title": title, "body": body, "labels": lbls})


# ---- the commands ----------------------------------------------------------

def cmd_lenses(args):
    lenses = load_lenses(args.file, args.tag)
    for lens in lenses:
        lens["missing"] = missing_paths(lens, ROOT)
    if args.json:
        json.dump(lenses, sys.stdout, indent=2)
        print()
        return 0
    print(f"{len(lenses)} lenses")
    for lens in lenses:
        print(f"{lens['n']}  {lens['model']} (verifier {lens['verifier']})  "
              f"{lens['name']}: {lens['goal']}  [{len(lens['questions'])} questions]"
              + ("  (hook)" if lens.get("source") == "hook" else ""))
        for p in lens["missing"]:
            print(f"   warning: lens {lens['n']}: no such file or folder: {p}")
    if any(lens["missing"] for lens in lenses):
        print("warning: edit the lens file to fit this project (review document, section 4)")
    return 0


def cmd_labels(_args):
    import scrum
    made = scrum.ensure_labels(audit_labels(load_lenses()))
    print("created: " + ", ".join(made) if made else "all labels exist")
    return 0


FREEZE_NAME = re.compile(r"^[A-Za-z0-9][\w.-]*$")


def freeze_title(name):
    return f"[Audit] {name} merge freeze"


def freeze_body(name):
    return (f"The audit `{name}` holds the merge freeze. No PR merges while this "
            "issue stays open.\n\n"
            "`merge-gate.py` fails every PR and names this issue. "
            "`scrum.py snapshot` and `orchestrate-next.py` show it.\n\n"
            f"The audit lead closes it after step 3 (`audit.py freeze close "
            f"{name}`). The developer may close the issue at any time. "
            "Rules: `.claude/skills/qizzical/docs/adversarial-review.md`.\n\n"
            "---\n_Generated by [Claude Code](https://claude.ai/code)_")


def plan_freeze(action, name, freezes):
    """What `freeze ACTION NAME` does, given the open freezes: a list of
    ("open", None) or ("close", issue number) or ("nothing", issue number).
    An empty list means that `close` found no freeze of that name."""
    held = [f for f in freezes if f["title"] == freeze_title(name)]
    if action == "open":
        return [("nothing", held[0]["number"])] if held else [("open", None)]
    return [("close", f["number"]) for f in held]


def cmd_freeze(args):
    import scrum
    if args.action != "status":
        if not args.name:
            raise ValueError(f"freeze {args.action} needs the audit name, such as wave-1")
        if not FREEZE_NAME.match(args.name):
            raise ValueError(f"not an audit name: {args.name!r}")
    freezes = ghlib.open_freezes()
    if args.action == "status":
        for f in freezes:
            print(f"#{f['number']} {f['title']} {f['url']}".rstrip())
        if not freezes:
            print("no audit merge freeze is open")
        return 0
    dry = "would " if args.dry_run else ""
    steps = plan_freeze(args.action, args.name, freezes)
    if not steps:
        names = ", ".join(f"#{f['number']} {f['title']}" for f in freezes) or "none"
        print(f"no open freeze for {args.name} (open: {names})", file=sys.stderr)
        return 1
    for step, number in steps:
        if step == "nothing":
            print(f"already open: #{number}")
        elif step == "open":
            print(f"{dry}open: {freeze_title(args.name)}")
            if not args.dry_run:
                scrum.ensure_labels([FREEZE_LABEL_DEF])
                made = ghlib.api("issues", "POST", {
                    "title": freeze_title(args.name), "body": freeze_body(args.name),
                    "labels": [ghlib.FREEZE_LABEL, "audit"]})
                print(f"opened #{made['number']}")
        else:
            print(f"{dry}close: #{number} {freeze_title(args.name)}")
            if not args.dry_run:
                ghlib.api(f"issues/{number}", "PATCH",
                          {"state": "closed", "state_reason": "completed"})
    return 0


def cmd_dedupe(args):
    findings = [f for p in args.reports for f in load(p)]
    kept, pairs = dedupe(findings)
    print(f"{len(findings)} findings, {len(kept)} after merging")
    for k in kept:
        print(f"{k['id']} [{k['severity']}] {k['location']}: {k['claim']}")
    for winner, loser in pairs:
        print(f"merged: {loser} into {winner}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(kept, fh, indent=2)
    return 0


def cmd_file(args):
    findings = [f for p in args.files for f in load(p)]
    titles = [] if args.dry_run and args.offline else gh_titles()
    filed, skipped = file_findings(findings, titles, gh_create, args.dry_run)
    verb = "to file" if args.dry_run else "filed"
    print(f"{len(filed)} {verb}, {len(skipped)} already filed")
    return 0


def cmd_fixed(args):
    for n in args.issues:
        print(f"{'would close' if args.dry_run else 'close'}: #{n} audit:fixed")
        if not args.dry_run:
            ghlib.api(f"issues/{n}/labels", "POST", {"labels": ["audit:fixed"]})
            ghlib.api(f"issues/{n}", "PATCH", {"state": "closed", "state_reason": "completed"})
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("lenses", help="check and print the lens file")
    n.add_argument("--json", action="store_true")
    n.add_argument("--file", help=f"the lens file (default {os.path.relpath(LENS_FILE, ROOT)})")
    n.add_argument("--tag", default="", help="the audit tag, passed to the audit-lenses hooks")
    n.set_defaults(fn=cmd_lenses)
    b = sub.add_parser("labels", help="create the audit labels that do not exist")
    b.set_defaults(fn=cmd_labels)
    d = sub.add_parser("dedupe")
    d.add_argument("reports", nargs="+")
    d.add_argument("--json", help="write the merged findings here")
    d.set_defaults(fn=cmd_dedupe)
    f = sub.add_parser("file")
    f.add_argument("files", nargs="+")
    f.add_argument("--dry-run", action="store_true")
    f.add_argument("--offline", action="store_true",
                   help="with --dry-run: do not ask GitHub which findings exist")
    f.set_defaults(fn=cmd_file)
    x = sub.add_parser("fixed")
    x.add_argument("issues", nargs="+", type=int)
    x.add_argument("--dry-run", action="store_true")
    x.set_defaults(fn=cmd_fixed)
    z = sub.add_parser("freeze", help="open, close, or list the merge freeze of an audit")
    z.add_argument("action", choices=("open", "close", "status"))
    z.add_argument("name", nargs="?", help="the audit name, such as wave-1")
    z.add_argument("--dry-run", action="store_true")
    z.set_defaults(fn=cmd_freeze)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    sys.exit(main())
