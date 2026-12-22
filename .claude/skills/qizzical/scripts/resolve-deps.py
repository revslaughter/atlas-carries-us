#!/usr/bin/env python3
"""Resolve a merge conflict in the `deps_files` of a PR branch (process section 6.2).

    .claude/skills/qizzical/scripts/resolve-deps.py PR

It works in a temporary worktree on a detached HEAD from origin/<branch>.
It merges origin/<base> into it with a merge commit. It never rebases and
never force-pushes (section 6.1).

    1. The merge conflicts in a file outside `deps_files`: stop, push
       nothing, name the files, exit 2. The implementer owns that conflict.
    2. The merge conflicts in a `deps_files` file, and the repo has no
       `resolve-conflict` hook (docs/hooks.md): stop, push nothing, exit 3.
       The skill cannot prove a repair that it does not know.
    3. Else take our side of each conflicted `deps_files` file and run the
       `resolve-conflict` hooks in the worktree. Each must exit 0: a hook
       repairs the files (a lock file, for example) and proves that the
       result builds and passes. After the hooks, the tree may differ from
       the merge only in `deps_files`; else stop, exit 1.
    4. Commit the merge and push it with `git push origin HEAD:<branch>`.
       A merge with no conflict skips step 3.

The merge commit changes only `deps_files` beyond the merge itself, so the
L1 verdict stays (section 3.4). The orchestrator confirms it in a new L2
comment.

Exit codes: 0 pushed (or nothing to merge), 1 a hook or a check failed,
2 the conflict reaches other files, 3 no hook.

Needs python3, git, and an authenticated `gh`. SCRUM_REPO sets the
repository, as for ghlib.py.
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import hooks  # noqa: E402
from config import SETTINGS  # noqa: E402


class Stop(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


def abort(tree):
    ghlib.git("merge", "--abort", check=False, cwd=tree)


def snapshot(tree):
    """{path: two-letter status} of `git status --porcelain` in the tree."""
    out = ghlib.git("status", "--porcelain", "--untracked-files=all", cwd=tree).stdout.splitlines()
    return {line[3:].split(" -> ")[-1]: line[:2] for line in out}


def resolve(tree, base_ref, branch, deps=None, run_hooks=None, remote="origin", state=None):
    """Merge base_ref into the checked-out HEAD of tree and push to branch.

    `run_hooks(tree, conflicted)` returns a list of error texts; the default
    runs the `resolve-conflict` hooks of `state` (default: this repo's).
    Returns a message. Raises Stop when it
    must not push."""
    deps = set(SETTINGS["deps_files"] if deps is None else deps)
    r = ghlib.git("merge", "--no-ff", "--no-commit", base_ref, check=False, cwd=tree)
    if "Already up to date" in r.stdout:
        return "branch already contains the base; nothing to do"
    conflicted = ghlib.git("diff", "--name-only", "--diff-filter=U", cwd=tree).stdout.split()
    others = sorted(set(conflicted) - deps)
    if r.returncode != 0 and not conflicted:
        abort(tree)
        raise Stop(f"merge failed: {r.stderr.strip() or r.stdout.strip()}", 1)
    if others:
        abort(tree)
        raise Stop("conflict in files outside deps_files, send it to the implementer: "
                   + ", ".join(others), 2)
    mine = sorted(set(conflicted) & deps)
    if mine:
        if not hooks.discover("resolve-conflict", state)[0]:
            abort(tree)
            raise Stop("no resolve-conflict hook in .qizzical/hooks/resolve-conflict/: "
                       "send the conflict to the implementer", 3)
        for f in mine:
            ghlib.git("checkout", "--ours", f, cwd=tree)
        before = snapshot(tree)
        errors = (run_hooks or (lambda d, c: default_hooks(d, c, state, base_ref, branch)))(tree, mine)
        if errors:
            abort(tree)
            raise Stop("; ".join(errors), 1)
        after = snapshot(tree)
        stray = sorted(p for p, s in after.items() if before.get(p) != s and p not in deps)
        if stray:
            abort(tree)
            raise Stop("the hooks changed files outside deps_files: " + ", ".join(stray), 1)
        touched = {p for p, s in after.items() if p in deps}
        ghlib.git("add", "--", *sorted(set(mine) | touched), cwd=tree)
    ghlib.git("commit", "--no-edit", "-m", f"Merge {base_ref} into {branch}", cwd=tree)
    ghlib.git("push", remote, f"HEAD:{branch}", cwd=tree)
    return f"pushed the merge commit to {branch}"


def default_hooks(tree, conflicted, state=None, base_ref="", head_ref=""):
    """Run the resolve-conflict hooks in the worktree. Returns error texts."""
    payload = {"conflicted": conflicted, "base_ref": base_ref, "head_ref": head_ref}
    _outs, errors = hooks.run_point("resolve-conflict", payload, tree, state)
    return errors


def pr_refs(pr):
    d = ghlib.api(f"pulls/{pr}")
    return d["head"]["ref"], d["base"]["ref"]


def main(argv):
    if len(argv) != 1 or not argv[0].isdigit():
        print(__doc__)
        return 2
    try:
        branch, base = pr_refs(argv[0])
        ghlib.git("fetch", "origin", base, branch, cwd=".")
        tmp = tempfile.mkdtemp(prefix="resolve-deps-")
        tree = os.path.join(tmp, "tree")
        try:
            ghlib.git("worktree", "add", "--detach", tree, f"origin/{branch}", cwd=".")
            print(resolve(tree, f"origin/{base}", branch))
        finally:
            ghlib.git("worktree", "remove", "--force", tree, check=False, cwd=".")
            shutil.rmtree(tmp, ignore_errors=True)
    except Stop as e:
        print(f"resolve-deps: {e}", file=sys.stderr)
        return e.code
    except subprocess.CalledProcessError as e:
        print(f"resolve-deps: git {' '.join(e.cmd[1:])} failed: "
              f"{e.stderr.strip() or e.stdout.strip()}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
