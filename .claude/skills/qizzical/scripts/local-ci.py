#!/usr/bin/env python3
"""The CI run on this machine, for when GitHub Actions cannot run
(.claude/skills/qizzical/docs/process.md, section 4.10).

    .claude/skills/qizzical/scripts/local-ci.py PR [--out RESULT.json] [--jobs a,b] [--keep]
    .claude/skills/qizzical/scripts/local-ci.py --branch --issue N [--base-ref main] [--out ...] [--jobs ...]

The second form is the pre-push check of an implementer: no PR yet. It runs
on the working tree of the current branch (uncommitted and untracked files
count) against origin/<base-ref>, prints the same lines, and adds the job
`owned-files` (the owned-files check of l2-precheck.py, with issue N). The
body of issue N stands in for the PR body of the guard.

The jobs are the `ci_jobs` setting of .qizzical/agentic.json (config.py). With
no such setting, one job `checks` runs the `checks` commands.

1. It makes a temporary worktree of the PR head merged with the current
   tip of the base branch. A merge conflict is a failure.
2. It picks the jobs that the changed files select. A job with `paths` runs
   when a changed file matches one. A job without `paths` runs unless every
   changed file matches `docs_only`. A diff with no files runs every job.
   The job `protected-paths` always runs: it is .claude/skills/qizzical/scripts/pr-guard.py,
   this checkout's copy, not the PR's.
3. It runs the commands of each job with `sh -c`, in the job's `cwd`. The
   first failed command ends the job, with one exception below. A command
   that runs longer than `ci_timeout` minutes fails with exit code 124. When
   the `testgate_env` setting names a variable, each command gets it: "0"
   on a PR into an `epic/*` branch, "1" on any other base (process section
   8.3). A job's own `env` overrides it.
4. It writes RESULT.json and prints one line for each job. A job that needs
   a program that is not on PATH is "not-run", and the reason is in the
   file. A job with no commands is "not-run" too. "not-run" does not block
   (section 4.10, rule 4).

A failed command whose log names failing tests (the `ci_failure_patterns`
setting) runs again on the base alone. When the base fails every test that
fails on the PR, that command reads "base-red": the PR did not cause it. The
job goes on to its next command, so a red base cannot hide a defect that the
PR adds later in the job. The job reads "base-red" when no command fails
for another reason, and "fail" otherwise. `ok` is false only for "fail".

The orchestrator does not judge the run. It passes RESULT.json to
.claude/skills/qizzical/scripts/merge-gate.py (--local-ci), which checks the head, the base,
and `ok`. The exit code is 0 when `ok` is true and 1 otherwise.

    {"pr": 12, "head": "<sha>", "base": "<sha>", "base_ref": "main",
     "strict": {}, "ok": true,
     "jobs": {"test": "pass", "web": "base-red", "docker": "not-run"},
     "reasons": {"docker": "docker is not installed"},
     "steps": [{"job": "test", "name": "make test", "exit": 0, "seconds": 41.2,
                "log": "/tmp/.../test-0-make-test.log"}]}
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import owned  # noqa: E402
from config import SETTINGS  # noqa: E402

GUARD = "protected-paths"
OWNED = "owned-files"
JOB_KEYS = {"run", "paths", "cwd", "needs", "env"}
# The identity of the throwaway commits (the merge, the snapshot).
IDENT = ["-c", "user.name=local-ci", "-c", "user.email=local-ci@localhost"]


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---- the settings ----------------------------------------------------------

def job_table(settings=None):
    """{name: job} from the `ci_jobs` setting, every key filled in. Without
    the setting, one job `checks` runs the `checks` commands. A malformed
    job is an error."""
    s = SETTINGS if settings is None else settings
    raw = s.get("ci_jobs") or {"checks": {"run": s.get("checks") or []}}
    table = {}
    for name, job in raw.items():
        where = f"ci_jobs.{name}"
        if name in (GUARD, OWNED):
            raise SystemExit(f"{where}: the name is reserved")
        if not isinstance(job, dict) or set(job) - JOB_KEYS:
            raise SystemExit(f"{where}: an object with the keys {', '.join(sorted(JOB_KEYS))}")
        full = {"run": [], "paths": [], "cwd": ".", "needs": [], "env": {}}
        full.update(job)
        for key in ("run", "paths", "needs"):
            if not isinstance(full[key], list) or not all(isinstance(x, str) for x in full[key]):
                raise SystemExit(f"{where}.{key}: a list of strings")
        if not isinstance(full["cwd"], str) or not isinstance(full["env"], dict):
            raise SystemExit(f"{where}: `cwd` is a string and `env` an object")
        for p in full["paths"]:
            try:
                re.compile(p)
            except re.error as e:
                raise SystemExit(f"{where}.paths: bad regular expression {p!r}: {e}")
        table[name] = full
    return table


def failure_patterns(settings=None):
    """The compiled `ci_failure_patterns`. A bad expression is an error."""
    s = SETTINGS if settings is None else settings
    out = []
    for p in s.get("ci_failure_patterns") or []:
        try:
            out.append(re.compile(p, re.M))
        except re.error as e:
            raise SystemExit(f"ci_failure_patterns: bad regular expression {p!r}: {e}")
    return out


def is_docs_only(files, settings=None):
    """True when every changed file matches `docs_only` (as merge-gate.py)."""
    s = SETTINGS if settings is None else settings
    pats = [re.compile(p) for p in s.get("docs_only") or []]
    return bool(files) and all(any(p.search(f) for p in pats) for f in files)


def select_jobs(files, table, docs_only):
    """The names of the jobs that these changed files select, in table order.
    `docs_only` says that every file is a docs file. No files means nothing
    to judge, so every job runs."""
    out = []
    for name, job in table.items():
        if job["paths"]:
            hit = not files or any(re.search(p, f) for f in files for p in job["paths"])
        else:
            hit = not docs_only
        if hit:
            out.append(name)
    return out


def missing_tool(job):
    """Why this machine cannot run the job, or None."""
    for tool in job["needs"]:
        if not shutil.which(tool):
            return f"{tool} is not installed"
    if not job["run"]:
        return "the job has no commands (set `ci_jobs`, or `checks` in .qizzical/agentic.json)"
    return None


# ---- logs and base-red -----------------------------------------------------

def failures(log_text, patterns):
    """The names of the failing tests in a log, by the failure patterns. A
    trailing duration (`0.5s`, `12ms`) is not part of a name."""
    names = set()
    for p in patterns:
        for m in p.finditer(log_text):
            name = (m.group(1) if p.groups else m.group(0)).strip()
            names.add(re.sub(r"\s+\(?[\d.]+\s*m?s\)?$", "", name))
    return names


def base_red(pr_names, base_log, patterns):
    """True when the base fails every test that fails on the PR. A log with
    no test names never counts: the PR may fail in a new way."""
    return bool(pr_names) and pr_names <= failures(base_log, patterns)


def read(path):
    with open(path, errors="replace") as f:
        return f.read()


# ---- running ---------------------------------------------------------------

class Trees:
    """The folder that commands run in, and the base folder that a failed
    command runs in again. The base folder is made when first needed."""

    def __init__(self, repo, tree, base, work):
        self.repo, self.tree, self.base, self.work = repo, tree, base, work
        self._base_tree = None

    def base_tree(self):
        if self._base_tree is None:
            path = os.path.join(self.work, "base")
            ghlib.git("worktree", "add", "-q", "--detach", path, self.base, cwd=self.repo)
            self._base_tree = path
        return self._base_tree

    def remove(self, *extra):
        for t in (self._base_tree, *extra):
            if t and os.path.isdir(t):
                subprocess.run(["git", "worktree", "remove", "--force", t],
                               cwd=self.repo, capture_output=True)


def run_step(name, argv, cwd, env, logdir, tag, job, timeout):
    """Run one command, log to logdir/tag.log. Returns the step record."""
    log = os.path.join(logdir, tag + ".log")
    start = time.time()
    with open(log, "w") as f:
        try:
            # Its own process group, so a timeout stops the children of the shell too.
            proc = subprocess.Popen(argv, cwd=cwd, env={**os.environ, **env}, stdout=f,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                f.write(f"\nlocal-ci: stopped after {timeout} seconds\n")
                code = 124
        except OSError as e:
            f.write(f"\nlocal-ci: cannot run: {e}\n")
            code = 127
    return {"job": job, "name": name, "exit": code,
            "seconds": round(time.time() - start, 1), "log": log}


def strict_for(base_ref, settings=None):
    """{variable: value} of the test gate switch (process section 8.3), or {}
    when the `testgate_env` setting is empty. Every gate opens ("1") unless
    the PR goes into an epic branch, where the gates stay shut ("0")."""
    s = SETTINGS if settings is None else settings
    name = s.get("testgate_env")
    return {name: "0" if base_ref.startswith("epic/") else "1"} if name else {}


def steps_for(name, table, ctx):
    """[(name, argv, cwd, env)] of a job."""
    if name == GUARD:
        guard = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pr-guard.py")
        return [("pr-guard", [sys.executable, "-B", guard, "--base", ctx["base"], "--head", ctx["head"],
                              "--base-ref", ctx["base_ref"], "--head-ref", ctx["head_ref"]],
                 ".", {"PR_BODY": ctx["body"]})]
    job = table[name]
    env = {**ctx.get("strict", {}), **{k: str(v) for k, v in job["env"].items()}}
    return [(cmd, ["sh", "-c", cmd], job["cwd"], env) for cmd in job["run"]]


def run_job(name, steps, trees, logdir, patterns, timeout):
    """(status, step records). A failed command that names failing tests is
    tried on the base alone: if the base fails the same tests, it is base-red
    and the job goes on."""
    out, status = [], "pass"
    for i, (cmd, argv, cwd, env) in enumerate(steps):
        tag = re.sub(r"\W+", "-", f"{name}-{i}-{cmd}").strip("-")[:80]
        s = run_step(cmd, argv, os.path.join(trees.tree, cwd), env, logdir, tag, name, timeout)
        out.append(s)
        if s["exit"] == 0:
            continue
        names = failures(read(s["log"]), patterns)
        if names:
            b = run_step(cmd + " (base)", argv, os.path.join(trees.base_tree(), cwd), env,
                         logdir, tag + "-base", name, timeout)
            out.append(b)
            if b["exit"] != 0 and base_red(names, read(b["log"]), patterns):
                status = "base-red"
                continue
        return "fail", out
    return status, out


def run_jobs(names, table, ctx, trees, logdir, result, patterns, timeout):
    """Run the named jobs and record the status of each in `result`."""
    for name in names:
        why = None if name == GUARD else missing_tool(table[name])
        if why:
            result["jobs"][name], result["reasons"][name] = "not-run", why
            continue
        status, steps = run_job(name, steps_for(name, table, ctx), trees, logdir, patterns, timeout)
        result["jobs"][name] = status
        result["steps"] += steps


def choose(arg, files, table, settings=None):
    """The job names to run: the --jobs list, else the guard and the jobs
    that the changed files select."""
    if arg:
        names = [n for n in arg.split(",") if n]
        bad = [n for n in names if n not in table and n != GUARD]
        if bad:
            raise SystemExit(f"local-ci: no such job: {', '.join(bad)} "
                             f"(jobs: {', '.join([GUARD, *table])})")
        return names
    return [GUARD, *select_jobs(files, table, is_docs_only(files, settings))]


def settle(result):
    """Set `ok`: true when no job failed. Call it only when the run ended
    by itself. A run that an error cut short keeps `ok` false."""
    result["ok"] = not any(s == "fail" for s in result["jobs"].values())


def write_result(result, out):
    result["finished"] = now()
    with open(out, "w") as f:
        json.dump(result, f, indent=1)


def report(result, title, out):
    print(title)
    for job, status in result["jobs"].items():
        reason = result["reasons"].get(job, "")
        failed = [s["log"] for s in result["steps"] if s["job"] == job and s["exit"]]
        print(f"  {status:<8} {job}" + (f": {reason}" if reason else "")
              + (f"  log: {failed[0]}" if failed else ""))
    if "merge" in result["reasons"]:
        print("  fail     merge: " + result["reasons"]["merge"])
    for p in result.get("judge", []):
        print(f"  judge    owned files: {p}")
    print(f"local-ci: {'PASS' if result['ok'] else 'FAIL'}  result: {out}")


# ---- the two modes ---------------------------------------------------------

def run_pr(repo, pr, jobs_arg=None, out=None, keep=False, table=None, patterns=None, timeout=None):
    """Run the local CI for a PR (the dict of the GitHub API) from the
    checkout `repo`. Returns (result, result file)."""
    table = table if table is not None else job_table()
    patterns = patterns if patterns is not None else failure_patterns()
    timeout = (timeout if timeout is not None else SETTINGS["ci_timeout"]) * 60
    n, base_ref, head = pr["number"], pr["base"]["ref"], pr["head"]["sha"]
    ghlib.git("fetch", "-q", "origin", base_ref, f"pull/{n}/head", cwd=repo)
    base = ghlib.git("rev-parse", f"origin/{base_ref}", cwd=repo).stdout.strip()
    work = tempfile.mkdtemp(prefix=f"local-ci-{n}-")
    tree = os.path.join(work, "pr")
    ctx = {"base": base, "head": head, "base_ref": base_ref, "head_ref": pr["head"]["ref"],
           "body": pr.get("body") or "", "strict": strict_for(base_ref)}
    result = {"pr": n, "head": head, "base": base, "base_ref": base_ref,
              "strict": ctx["strict"], "ok": False,
              "jobs": {}, "reasons": {}, "steps": [], "started": now()}
    out = out or os.path.join(work, "result.json")
    trees = Trees(repo, tree, base, work)
    try:
        ghlib.git("worktree", "add", "-q", "--detach", tree, base, cwd=repo)
        merged = subprocess.run(["git", *IDENT, "merge", "-q", "--no-edit", head], cwd=tree,
                                capture_output=True, text=True)
        if merged.returncode:
            result["reasons"]["merge"] = "the PR head does not merge into the base: " + \
                (merged.stdout + merged.stderr).strip()[-300:]
        else:
            files = ghlib.git("diff", "--name-only", "--no-renames", f"{base}...{head}",
                              cwd=repo).stdout.split()
            run_jobs(choose(jobs_arg, files, table), table, ctx, trees, work, result,
                     patterns, timeout)
            settle(result)
    finally:
        write_result(result, out)
        if not keep:
            trees.remove(tree)
    return result, out


def snapshot(tree):
    """A commit of the working tree (tracked, changed, and untracked files)
    on top of HEAD, made with a private index: the branch and the real index
    stay as they are."""
    idx = os.path.join(tempfile.mkdtemp(prefix="local-ci-idx-"), "index")
    env = {**os.environ, "GIT_INDEX_FILE": idx}

    def sh(*a):
        return ghlib.git(*a, cwd=tree, env=env).stdout.strip()

    sh("read-tree", "HEAD")
    sh("add", "-A")
    return sh(*IDENT, "commit-tree", sh("write-tree"), "-p", "HEAD", "-m", "local-ci snapshot")


def owned_files_job(files, issue_body):
    """(status, reason, judge lines) of the owned-files job."""
    findings, prose = owned.check_range(files, issue_body)
    return ("fail" if findings else "pass"), "; ".join(findings), prose


def run_branch(repo, issue_number, issue_body, base_ref="main", jobs_arg=None, out=None,
               keep=False, table=None, patterns=None, timeout=None):
    """The no-PR mode: the working tree of the current branch. Returns
    (result, result file)."""
    table = table if table is not None else job_table()
    patterns = patterns if patterns is not None else failure_patterns()
    timeout = (timeout if timeout is not None else SETTINGS["ci_timeout"]) * 60
    ghlib.git("fetch", "-q", "origin", base_ref, cwd=repo)
    base = ghlib.git("rev-parse", f"origin/{base_ref}", cwd=repo).stdout.strip()
    head = snapshot(repo)
    branch = ghlib.git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo).stdout.strip()
    work = tempfile.mkdtemp(prefix="local-ci-branch-")
    ctx = {"base": base, "head": head, "base_ref": base_ref, "head_ref": branch,
           "body": f"Closes #{issue_number}\n\n{issue_body}", "strict": strict_for(base_ref)}
    result = {"branch": branch, "issue": issue_number, "head": head, "base": base,
              "base_ref": base_ref, "strict": ctx["strict"], "ok": False, "jobs": {},
              "reasons": {}, "steps": [], "judge": [], "started": now()}
    out = out or os.path.join(work, "result.json")
    trees = Trees(repo, repo, base, work)
    try:
        files = ghlib.git("diff", "--name-only", "--no-renames", f"{base}...{head}",
                          cwd=repo).stdout.split()
        run_jobs(choose(jobs_arg, files, table), table, ctx, trees, work, result, patterns, timeout)
        status, why, judge = owned_files_job(files, issue_body)
        result["jobs"][OWNED], result["judge"] = status, judge
        if why:
            result["reasons"][OWNED] = why
        settle(result)
    finally:
        write_result(result, out)
        if not keep:
            trees.remove()
    return result, out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pr", type=int, nargs="?")
    ap.add_argument("--branch", action="store_true", help="no PR: run on the working tree")
    ap.add_argument("--issue", type=int, help="with --branch: the WP issue number")
    ap.add_argument("--base-ref", default="main", help="with --branch: the base branch")
    ap.add_argument("--out", help="result file (default: in the temporary folder)")
    ap.add_argument("--jobs", help="comma list; default: the jobs the changed files select")
    ap.add_argument("--keep", action="store_true", help="keep the worktrees")
    args = ap.parse_args(argv)
    if args.branch:
        if not args.issue:
            ap.error("--branch needs --issue N")
    elif not args.pr:
        ap.error("give PR, or --branch --issue N")
    try:
        repo = ghlib.git("rev-parse", "--show-toplevel").stdout.strip()
        if args.branch:
            body = ghlib.api(f"issues/{args.issue}").get("body") or ""
            result, out = run_branch(repo, args.issue, body, args.base_ref, args.jobs, args.out,
                                     args.keep)
            title = (f"local CI for {result['branch']} (issue #{args.issue}): working tree against "
                     f"{args.base_ref} {result['base'][:12]}")
        else:
            result, out = run_pr(repo, ghlib.api(f"pulls/{args.pr}"), args.jobs, args.out, args.keep)
            title = (f"local CI for #{args.pr}: head {result['head'][:12]} merged into "
                     f"{result['base_ref']} {result['base'][:12]}")
    except subprocess.CalledProcessError as e:
        sys.exit(f"local-ci: git {' '.join(e.cmd[1:3])} failed: {(e.stderr or '').strip()[-300:]}")
    report(result, title, out)
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
