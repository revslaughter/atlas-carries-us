#!/usr/bin/env python3
"""Repo hooks: rules that a repository adds to the qizzical workflow (docs/hooks.md).

    .claude/skills/qizzical/scripts/hooks.py list
    .claude/skills/qizzical/scripts/hooks.py pre-start N [N ...] [--post]

A hook is an executable file in `.qizzical/hooks/<point>/`. The skill runs the
files of a point in name order. A hook reads one JSON object on standard
input and prints one JSON object on standard output. Exit code 0 means the
output counts. Any other code, a timeout, or output that is not the right
JSON counts as a hook failure.

The points are `check-diff`, `pre-start`, `resolve-conflict`, and
`audit-lenses`. The scripts that own each point call the functions of this
module. This module never lets a hook waive a finding of the skill: it only
returns findings to add.

`list` prints each hook and warns about a file without the executable bit.
`pre-start` runs the `pre-start` hooks for the issues N and prints the
comments they ask for. With --post it posts each one once, keyed by its
marker.

The hooks come from `.qizzical/` next to the copy of the scripts that runs.
CI runs the guard from the base commit, so it runs the hooks of the base
commit too. A hook runs in `root`, the checkout that holds the code to read.

Needs python3. `pre-start --post` needs an authenticated `gh`.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from config import SETTINGS, STATE  # noqa: E402

POINTS = ("check-diff", "pre-start", "resolve-conflict", "audit-lenses")
VERSION = 1
# The hook gets these variables and no others, plus any QIZZICAL_*.
ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "CI", "GH_TOKEN", "GITHUB_TOKEN",
            "GH_REPO", "SCRUM_REPO", "GITHUB_REPOSITORY")


class HookError(Exception):
    """A hook failed. The text names the hook and the reason."""


def hook_dir(point, state=None):
    """The folder that holds the hooks of `point`."""
    return os.path.join(state or STATE, "hooks", point)


def discover(point, state=None):
    """(runnable, skipped): the paths of the executable files of a point in
    name order, and the names of the files that lack the executable bit.
    Folders, names that start with "." or "_" or "test_", and README.md are
    ignored, so a hook folder may hold its own tests."""
    folder = hook_dir(point, state)
    runnable, skipped = [], []
    if not os.path.isdir(folder):
        return runnable, skipped
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if name.startswith((".", "_")) or not os.path.isfile(path):
            continue
        if name.startswith("test_") or name == "README.md":
            continue
        if os.access(path, os.X_OK):
            runnable.append(path)
        else:
            skipped.append(name)
    return runnable, skipped


def hook_env():
    """The environment of a hook: the allow-list and any QIZZICAL_* variable."""
    return {k: v for k, v in os.environ.items() if k in ENV_KEEP or k.startswith("QIZZICAL_")}


def run_hook(path, payload, root, timeout=None):
    """Run one hook and return its output object. Raises HookError."""
    name = os.path.basename(path)
    timeout = timeout or SETTINGS["hook_timeout"]
    try:
        r = subprocess.run([path], input=json.dumps(payload), capture_output=True, text=True,
                           cwd=root, env=hook_env(), timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HookError(f"hook {name} ran longer than {timeout} s")
    except OSError as e:
        raise HookError(f"hook {name} did not start: {e}")
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
        raise HookError(f"hook {name} exited {r.returncode}: {tail[0][:200]}")
    try:
        out = json.loads(r.stdout)
    except ValueError:
        raise HookError(f"hook {name} printed no JSON object")
    if not isinstance(out, dict):
        raise HookError(f"hook {name} printed no JSON object")
    return out


def run_point(point, payload, root, state=None, timeout=None):
    """Run every hook of `point`. Returns ([(hook name, output)], [error text])."""
    outs, errors = [], []
    body = dict(payload, version=VERSION, point=point, root=root)
    for path in discover(point, state)[0]:
        try:
            outs.append((os.path.basename(path), run_hook(path, body, root, timeout)))
        except HookError as e:
            errors.append(str(e))
    return outs, errors


# ---- check-diff ----------------------------------------------------------

def check_diff(payload, root, state=None, timeout=None):
    """(blocks, notes): the findings of the `check-diff` hooks, as text lines
    `<rule>: <file>:<line> <message>`. A hook failure is one block."""
    outs, errors = run_point("check-diff", payload, root, state, timeout)
    blocks = [f"hook: {e}" for e in errors]
    notes = []
    for name, out in outs:
        for f in out.get("findings") or []:
            if not isinstance(f, dict) or not f.get("message"):
                blocks.append(f"hook: hook {name} printed a finding with no message")
                continue
            where = f.get("file") or ""
            if where and f.get("line"):
                where += f":{f['line']}"
            text = f"{f.get('rule') or name}: " + (where + " " if where else "") + str(f["message"])
            # Only the word "note" lowers a finding. Anything else blocks.
            (notes if f.get("severity") == "note" else blocks).append(text)
    return blocks, notes


# ---- pre-start -----------------------------------------------------------

def pre_start(issues, root, state=None, timeout=None):
    """([comment dicts], [warning text]) from the `pre-start` hooks. A comment
    has issue (int), marker (str), and body (str). Hook failures only warn."""
    outs, errors = run_point("pre-start", {"issues": issues}, root, state, timeout)
    comments, warnings = [], list(errors)
    for name, out in outs:
        for c in out.get("comments") or []:
            if isinstance(c, dict) and isinstance(c.get("issue"), int) and c.get("marker") and c.get("body"):
                comments.append({"issue": c["issue"], "marker": str(c["marker"]), "body": str(c["body"])})
            else:
                warnings.append(f"hook {name} printed a comment without issue, marker, and body")
    return comments, warnings


def comment_text(comment):
    """The posted text: the marker line, the standard heading, then the body."""
    return f"<!-- {comment['marker']} -->\n**Orchestrator note.**\n\n{comment['body']}"


# ---- audit-lenses --------------------------------------------------------

def audit_lenses(payload, root, state=None, timeout=None):
    """([lens dict], [warning text]) from the `audit-lenses` hooks. The dicts
    are as the hook printed them: name, goal, files, model, questions. The
    caller checks and numbers them."""
    outs, errors = run_point("audit-lenses", payload, root, state, timeout)
    lenses = []
    for name, out in outs:
        for lens in out.get("lenses") or []:
            if isinstance(lens, dict):
                lenses.append(lens)
            else:
                errors.append(f"hook {name} printed a lens that is not an object")
    return lenses, errors


# ---- commands ------------------------------------------------------------

def git_root():
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else os.getcwd()


def cmd_list(_args):
    total = 0
    for point in POINTS:
        runnable, skipped = discover(point)
        for path in runnable:
            print(f"{point}/{os.path.basename(path)}")
            total += 1
        for name in skipped:
            print(f"warning: {point}/{name} has no executable bit, so it does not run")
    print(f"{total} hook(s)")
    return 0


def cmd_pre_start(args):
    import ghlib
    import owned
    issues = []
    for n in args.issues:
        it = ghlib.api(f"issues/{n}")
        patterns, prose, _ = owned.parse(ghlib.section(it.get("body") or "", "Owned files"))
        issues.append({"number": n, "title": it.get("title") or "", "body": it.get("body") or "",
                       "owned": patterns, "owned_prose": prose})
    comments, warnings = pre_start(issues, git_root())
    for w in warnings:
        print(f"warning: {w}")
    if not comments:
        print("pre-start: no comment asked for")
    for c in comments:
        print(f"#{c['issue']} [{c['marker']}]: {c['body'].splitlines()[0][:100]}")
        if args.post:
            have = ghlib.pages(f"issues/{c['issue']}/comments")
            if any(f"<!-- {c['marker']} -->" in (x.get("body") or "") for x in have):
                print(f"#{c['issue']}: {c['marker']} already posted")
                continue
            ghlib.api(f"issues/{c['issue']}/comments", "POST", {"body": comment_text(c)})
            print(f"#{c['issue']}: {c['marker']} posted")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list the hooks and warn about files that cannot run").set_defaults(fn=cmd_list)
    p = sub.add_parser("pre-start", help="run the pre-start hooks for these issues")
    p.add_argument("issues", nargs="+", type=int)
    p.add_argument("--post", action="store_true", help="post each comment once")
    p.set_defaults(fn=cmd_pre_start)
    args = ap.parse_args(argv)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
