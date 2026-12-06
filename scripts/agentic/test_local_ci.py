#!/usr/bin/env python3
"""Tests for scripts/agentic/local-ci.py. No network. The run tests use real
shell commands and real git repositories in temporary folders.

    python3 -B scripts/agentic/test_local_ci.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("local_ci", os.path.join(HERE, "local-ci.py"))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

PATTERNS = lc.failure_patterns({"ci_failure_patterns": [
    r"^\s*--- FAIL: (\S+)", r"^FAILED (\S+)", r"^(?:FAIL|ERROR): (.+?)\s*$",
    r"^\s*(?:FAIL|×)\s+(\S.*?)\s*$"]})
DOCS = ["\\.md$", "^docs/"]


def read_json(path):
    with open(path) as f:
        return json.load(f)


def table(**jobs):
    return lc.job_table({"ci_jobs": jobs})


class JobTable(unittest.TestCase):
    def test_no_setting_runs_the_checks_as_one_job(self):
        t = lc.job_table({"checks": ["make lint", "make test"]})
        self.assertEqual(list(t), ["checks"])
        self.assertEqual(t["checks"]["run"], ["make lint", "make test"])
        self.assertEqual((t["checks"]["paths"], t["checks"]["cwd"]), ([], "."))

    def test_empty_checks_make_an_empty_job(self):
        self.assertEqual(lc.job_table({})["checks"]["run"], [])

    def test_jobs_get_every_key(self):
        t = table(web={"run": ["npm test"], "cwd": "web", "paths": ["^web/"], "needs": ["npm"],
                       "env": {"CI": "1"}})
        self.assertEqual(t["web"], {"run": ["npm test"], "paths": ["^web/"], "cwd": "web",
                                    "needs": ["npm"], "env": {"CI": "1"}})

    def test_bad_jobs_are_errors(self):
        for bad in ({"a": {"run": "make"}},                 # not a list
                    {"a": {"run": ["x"], "path": ["x"]}},   # unknown key
                    {"a": {"run": ["x"], "paths": ["("]}},  # bad expression
                    {"a": {"run": ["x"], "cwd": 3}},
                    {"a": ["x"]},
                    {lc.GUARD: {"run": ["x"]}},
                    {lc.OWNED: {"run": ["x"]}}):
            with self.assertRaises(SystemExit, msg=str(bad)):
                lc.job_table({"ci_jobs": bad})

    def test_bad_failure_pattern_is_an_error(self):
        with self.assertRaises(SystemExit):
            lc.failure_patterns({"ci_failure_patterns": ["("]})


class Select(unittest.TestCase):
    T = table(py={"run": ["a"], "paths": ["\\.py$"]},
              web={"run": ["b"], "paths": ["^web/"]},
              all={"run": ["c"]})

    def pick(self, files):
        docs = lc.is_docs_only(files, {"docs_only": DOCS})
        return lc.select_jobs(files, self.T, docs)

    def test_paths_pick_jobs(self):
        self.assertEqual(self.pick(["src/a.py"]), ["py", "all"])
        self.assertEqual(self.pick(["web/a.ts"]), ["web", "all"])
        self.assertEqual(self.pick(["src/a.py", "web/a.ts"]), ["py", "web", "all"])

    def test_docs_only_runs_only_jobs_with_paths_that_match(self):
        self.assertEqual(self.pick(["docs/a.md"]), [])
        self.assertEqual(self.pick(["README.md", "docs/b.md"]), [])

    def test_a_docs_file_among_code_is_not_docs_only(self):
        self.assertEqual(self.pick(["docs/a.md", "src/a.py"]), ["py", "all"])

    def test_a_path_job_can_pick_a_docs_file(self):
        t = table(lint={"run": ["x"], "paths": ["\\.md$"]}, all={"run": ["y"]})
        self.assertEqual(lc.select_jobs(["a.md"], t, True), ["lint"])

    def test_no_files_runs_every_job(self):
        self.assertEqual(self.pick([]), ["py", "web", "all"])

    def test_choose_adds_the_guard_first(self):
        self.assertEqual(lc.choose(None, ["src/a.py"], self.T, {"docs_only": DOCS}),
                         [lc.GUARD, "py", "all"])

    def test_choose_with_a_list_and_a_bad_name(self):
        self.assertEqual(lc.choose("web,protected-paths", [], self.T), ["web", "protected-paths"])
        with self.assertRaises(SystemExit):
            lc.choose("nope", [], self.T)


class Failures(unittest.TestCase):
    def test_names_in_common_formats(self):
        log = ("--- FAIL: TestA (0.00s)\n"
               "FAILED tests/test_b.py::test_b - assert 1 == 2\n"
               "FAIL: test_c (mod.Case)\nERROR: test_d (mod.Case)\n"
               " FAIL  src/e.test.ts > works\n"
               " × src/f.test.ts > breaks\n"
               "FAIL\texample.com/pkg\t0.512s\n")
        self.assertEqual(lc.failures(log, PATTERNS), {
            "TestA", "tests/test_b.py::test_b", "test_c (mod.Case)", "test_d (mod.Case)",
            "src/e.test.ts > works", "src/f.test.ts > breaks", "example.com/pkg"})

    def test_a_duration_is_not_part_of_a_name(self):
        a = lc.failures("FAIL\tm/pkg\t0.5s\n", PATTERNS)
        b = lc.failures("FAIL\tm/pkg\t12.1s\n", PATTERNS)
        self.assertEqual(a, b)

    def test_base_red(self):
        mine = {"A", "B"}
        self.assertTrue(lc.base_red(mine, "--- FAIL: A\n--- FAIL: B\n--- FAIL: C\n", PATTERNS))
        self.assertFalse(lc.base_red(mine, "--- FAIL: A\n", PATTERNS))
        self.assertFalse(lc.base_red(set(), "--- FAIL: A\n", PATTERNS))


class Missing(unittest.TestCase):
    def test_needs_and_empty_jobs(self):
        t = table(a={"run": ["x"], "needs": ["no-such-program-xyz"]}, b={"run": []},
                  c={"run": ["x"], "needs": ["sh"]})
        self.assertEqual(lc.missing_tool(t["a"]), "no-such-program-xyz is not installed")
        self.assertIn("no commands", lc.missing_tool(t["b"]))
        self.assertIsNone(lc.missing_tool(t["c"]))


class RunJob(unittest.TestCase):
    """Real commands. `base` and `tree` are two folders that differ in a file."""

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.tree = os.path.join(self.work, "tree")
        self.base = os.path.join(self.work, "base")
        for d in (self.tree, self.base):
            os.makedirs(d)
        self.trees = lc.Trees(self.work, self.tree, "unused", self.work)
        self.trees._base_tree = self.base      # no git here: the base folder is ready

    def put(self, folder, name, text):
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)

    def run_job(self, *cmds, timeout=30, cwd="."):
        t = table(j={"run": list(cmds), "cwd": cwd})
        steps = lc.steps_for("j", t, {})
        return lc.run_job("j", steps, self.trees, self.work, PATTERNS, timeout)

    def test_pass(self):
        status, steps = self.run_job("true", "echo hi")
        self.assertEqual((status, [s["exit"] for s in steps]), ("pass", [0, 0]))
        self.assertIn("hi", lc.read(steps[1]["log"]))

    def test_the_first_failure_ends_the_job(self):
        status, steps = self.run_job("true", "exit 3", "echo never")
        self.assertEqual(status, "fail")
        self.assertEqual([s["exit"] for s in steps], [0, 3])

    def test_a_failure_with_no_test_names_is_not_tried_on_the_base(self):
        status, steps = self.run_job("echo lint error; exit 1")
        self.assertEqual((status, len(steps)), ("fail", 1))

    def test_base_red(self):
        for d in (self.tree, self.base):
            self.put(d, "t.sh", "echo 'FAIL: test_a (m.C)'; exit 1\n")
        status, steps = self.run_job("sh t.sh")
        self.assertEqual(status, "base-red")
        self.assertEqual([s["name"] for s in steps], ["sh t.sh", "sh t.sh (base)"])

    def test_a_new_failure_is_a_failure(self):
        self.put(self.tree, "t.sh", "echo 'FAIL: test_a (m.C)'; echo 'FAIL: test_b (m.C)'; exit 1\n")
        self.put(self.base, "t.sh", "echo 'FAIL: test_a (m.C)'; exit 1\n")
        self.assertEqual(self.run_job("sh t.sh")[0], "fail")

    def test_a_green_base_means_the_pr_broke_it(self):
        self.put(self.tree, "t.sh", "echo 'FAIL: test_a (m.C)'; exit 1\n")
        self.put(self.base, "t.sh", "exit 0\n")
        self.assertEqual(self.run_job("sh t.sh")[0], "fail")

    def test_base_red_does_not_hide_a_later_failure(self):
        for d in (self.tree, self.base):
            self.put(d, "t.sh", "echo 'FAIL: test_a (m.C)'; exit 1\n")
        status, steps = self.run_job("sh t.sh", "echo build broke; exit 2")
        self.assertEqual(status, "fail")
        self.assertEqual(steps[-1]["exit"], 2)

    def test_base_red_then_pass_stays_base_red(self):
        for d in (self.tree, self.base):
            self.put(d, "t.sh", "echo 'FAIL: test_a (m.C)'; exit 1\n")
        status, steps = self.run_job("sh t.sh", "echo fine")
        self.assertEqual((status, steps[-1]["exit"]), ("base-red", 0))

    def test_cwd(self):
        os.makedirs(os.path.join(self.tree, "sub"))
        self.put(os.path.join(self.tree, "sub"), "here.txt", "x")
        self.assertEqual(self.run_job("test -f here.txt", cwd="sub")[0], "pass")
        self.assertEqual(self.run_job("test -f here.txt")[0], "fail")

    def test_missing_cwd_fails_with_a_reason_in_the_log(self):
        status, steps = self.run_job("true", cwd="no/such/folder")
        self.assertEqual((status, steps[0]["exit"]), ("fail", 127))
        self.assertIn("cannot run", lc.read(steps[0]["log"]))

    def test_timeout(self):
        status, steps = self.run_job("sleep 5", timeout=0.3)
        self.assertEqual((status, steps[0]["exit"]), ("fail", 124))
        self.assertIn("stopped after", lc.read(steps[0]["log"]))

    def test_timeout_stops_the_children_too(self):
        late = os.path.join(self.tree, "late.txt")
        status, _ = self.run_job(f"(sleep 0.6; touch {late}) & wait", timeout=0.2)
        self.assertEqual(status, "fail")
        time.sleep(1.0)
        self.assertFalse(os.path.exists(late))

    def test_env(self):
        t = table(j={"run": ['test "$FLAG" = on'], "env": {"FLAG": "on"}})
        steps = lc.steps_for("j", t, {})
        self.assertEqual(lc.run_job("j", steps, self.trees, self.work, PATTERNS, 30)[0], "pass")

    def test_the_gate_switch_reaches_the_command_and_the_job_env_wins(self):
        t = table(j={"run": ['test "$GATE" = 0 && test "$FLAG" = on'], "env": {"FLAG": "on"}},
                  k={"run": ['test "$GATE" = pinned'], "env": {"GATE": "pinned"}})
        ctx = {"strict": {"GATE": "0"}}
        for name in ("j", "k"):
            steps = lc.steps_for(name, t, ctx)
            self.assertEqual(lc.run_job(name, steps, self.trees, self.work, PATTERNS, 30)[0],
                             "pass", name)

    def test_the_base_run_gets_the_same_gate_switch(self):
        # The command fails with a named test only while GATE is 0. The rerun
        # on the base must see GATE=0 too, or it passes and "base-red" turns
        # into "fail".
        cmd = 'if [ "$GATE" = 0 ]; then echo "--- FAIL: TestX"; exit 1; fi'
        t = table(j={"run": [cmd]})
        steps = lc.steps_for("j", t, {"strict": {"GATE": "0"}})
        self.assertEqual(lc.run_job("j", steps, self.trees, self.work, PATTERNS, 30)[0], "base-red")
        steps = lc.steps_for("j", t, {"strict": {"GATE": "1"}})
        self.assertEqual(lc.run_job("j", steps, self.trees, self.work, PATTERNS, 30)[0], "pass")


class Strict(unittest.TestCase):
    """The test gate switch (process section 8.3)."""

    def test_epic_base_is_shut_and_any_other_base_is_open(self):
        s = {"testgate_env": "TESTGATE_STRICT"}
        self.assertEqual(lc.strict_for("main", s), {"TESTGATE_STRICT": "1"})
        self.assertEqual(lc.strict_for("epic/auth", s), {"TESTGATE_STRICT": "0"})
        self.assertEqual(lc.strict_for("release/epic/x", s), {"TESTGATE_STRICT": "1"})

    def test_no_setting_sets_nothing(self):
        self.assertEqual(lc.strict_for("epic/auth", {"testgate_env": ""}), {})
        self.assertEqual(lc.strict_for("main", {}), {})
        self.assertEqual(lc.strict_for("main"), {})  # the default settings

    def test_the_guard_step_is_not_given_the_switch(self):
        ctx = {"base": "b", "head": "h", "base_ref": "main", "head_ref": "x", "body": "",
               "strict": {"G": "1"}}
        steps = lc.steps_for(lc.GUARD, {}, ctx)
        self.assertEqual(steps[0][3], {"PR_BODY": ""})


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, check=True).stdout.strip()


class Repo:
    """An origin with a `main` branch, a clone of it, and a PR branch pushed
    to refs/pull/1/head, as GitHub keeps it."""

    def __init__(self, base_files, pr_files):
        root = os.path.realpath(tempfile.mkdtemp())
        self.origin = os.path.join(root, "origin.git")
        self.clone = os.path.join(root, "clone")
        git(root, "init", "-q", "--bare", "-b", "main", self.origin)
        git(root, "clone", "-q", self.origin, self.clone)
        git(self.clone, "checkout", "-q", "-b", "main")
        self.write(base_files)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", "base")
        git(self.clone, "push", "-q", "origin", "main")
        git(self.clone, "checkout", "-q", "-b", "wp/1-x")
        self.write(pr_files)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", "pr")
        self.head = git(self.clone, "rev-parse", "HEAD")
        git(self.clone, "push", "-q", "origin", "HEAD:refs/pull/1/head")
        git(self.clone, "checkout", "-q", "main")

    def write(self, files):
        for name, text in files.items():
            path = os.path.join(self.clone, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)

    def pr(self, body=""):
        return {"number": 1, "body": body, "base": {"ref": "main"},
                "head": {"sha": self.head, "ref": "wp/1-x"}}


class RunPr(unittest.TestCase):
    def go(self, repo, jobs, **kw):
        result, out = lc.run_pr(repo.clone, repo.pr(), table=table(**jobs),
                                patterns=PATTERNS, timeout=1, **kw)
        self.assertEqual(read_json(out)["jobs"], result["jobs"])
        return result

    def test_runs_the_merged_tree(self):
        # The PR adds b.txt, and main has a.txt. The job needs both.
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        r = self.go(repo, {"both": {"run": ["test -f a.txt && test -f b.txt"]}})
        self.assertTrue(r["ok"])
        self.assertEqual(r["jobs"], {"protected-paths": "pass", "both": "pass"})
        self.assertEqual(r["head"], repo.head)
        self.assertEqual(r["base"], git(repo.clone, "rev-parse", "origin/main"))
        self.assertEqual((r["pr"], r["base_ref"]), (1, "main"))

    def test_the_base_moves_on(self):
        # main moves after the PR branched: the run must see the new tip.
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        repo.write({"c.txt": "c"})
        git(repo.clone, "add", "-A")
        git(repo.clone, "commit", "-q", "-m", "more")
        git(repo.clone, "push", "-q", "origin", "main")
        r = self.go(repo, {"j": {"run": ["test -f c.txt"]}})
        self.assertTrue(r["ok"])
        self.assertEqual(r["base"], git(repo.clone, "rev-parse", "origin/main"))

    def test_a_failure_makes_ok_false(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        r = self.go(repo, {"j": {"run": ["exit 1"]}})
        self.assertFalse(r["ok"])
        self.assertEqual(r["jobs"]["j"], "fail")

    def test_not_run_and_base_red_do_not_block(self):
        repo = Repo({"t.sh": "echo 'FAIL: test_a (m.C)'; exit 1\n"}, {"b.txt": "b"})
        r = self.go(repo, {"red": {"run": ["sh t.sh"]},
                           "tool": {"run": ["x"], "needs": ["no-such-program-xyz"]}})
        self.assertTrue(r["ok"])
        self.assertEqual((r["jobs"]["red"], r["jobs"]["tool"]), ("base-red", "not-run"))
        self.assertIn("not installed", r["reasons"]["tool"])

    def test_a_merge_conflict_is_a_failure(self):
        repo = Repo({"a.txt": "base\n"}, {"a.txt": "pr\n"})
        repo.write({"a.txt": "main moved\n"})
        git(repo.clone, "add", "-A")
        git(repo.clone, "commit", "-q", "-m", "moved")
        git(repo.clone, "push", "-q", "origin", "main")
        r = self.go(repo, {"j": {"run": ["true"]}})
        self.assertFalse(r["ok"])
        self.assertIn("does not merge", r["reasons"]["merge"])
        self.assertEqual(r["jobs"], {})

    def test_paths_select_jobs_by_the_diff(self):
        repo = Repo({"a.txt": "a"}, {"web/x.ts": "x"})
        r = self.go(repo, {"py": {"run": ["true"], "paths": ["\\.py$"]},
                           "web": {"run": ["true"], "paths": ["^web/"]}})
        self.assertEqual(sorted(r["jobs"]), ["protected-paths", "web"])

    def test_jobs_argument(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        r = self.go(repo, {"x": {"run": ["true"]}, "y": {"run": ["exit 1"]}}, jobs_arg="x")
        self.assertEqual(r["jobs"], {"x": "pass"})

    def test_worktrees_are_removed_unless_kept(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        self.go(repo, {"j": {"run": ["true"]}})
        self.assertEqual(git(repo.clone, "worktree", "list").count("\n"), 0)
        self.go(repo, {"j": {"run": ["true"]}}, keep=True)
        self.assertEqual(git(repo.clone, "worktree", "list").count("\n"), 1)

    def test_a_cut_short_run_is_not_ok(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        pr = repo.pr()
        pr["head"]["sha"] = "0" * 40           # not in the repository
        out = os.path.join(tempfile.mkdtemp(), "r.json")
        # The merge fails, which is a result, not an error.
        result, _ = lc.run_pr(repo.clone, pr, table=table(j={"run": ["true"]}), out=out,
                              patterns=PATTERNS, timeout=1)
        self.assertFalse(result["ok"])
        self.assertFalse(read_json(out)["ok"])

    def test_guard_runs_in_the_pr_checkout(self):
        # A PR that closes no issue: the guard needs no network, and passes.
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        r = self.go(repo, {})
        self.assertEqual(r["jobs"]["protected-paths"], "pass")
        self.assertEqual(r["steps"][0]["name"], "pr-guard")

    def test_the_default_job_without_checks_is_not_run(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        result, _ = lc.run_pr(repo.clone, repo.pr(), table=lc.job_table({}), patterns=PATTERNS,
                              timeout=1)
        self.assertEqual(result["jobs"]["checks"], "not-run")
        self.assertTrue(result["ok"])


class MergeGateContract(unittest.TestCase):
    """merge-gate.py reads the file that this script writes."""

    def gate(self, repo, jobs, **overrides):
        spec = importlib.util.spec_from_file_location("merge_gate", os.path.join(HERE, "merge-gate.py"))
        mg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mg)
        result, out = lc.run_pr(repo.clone, repo.pr(), table=table(**jobs), patterns=PATTERNS, timeout=5)
        with open(out) as f:
            local = json.load(f)       # through the file, as the orchestrator does
        true_base = local["base"]
        local.update(overrides)
        return mg.gate_ci(["src/a.py"], ("out-of-minutes", "billing"), local, repo.head, true_base)

    def test_pass(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        ok, why = self.gate(repo, {"j": {"run": ["true"]}})
        self.assertTrue(ok, why)

    def test_fail_blocks_and_names_the_job(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        ok, why = self.gate(repo, {"j": {"run": ["exit 1"]}})
        self.assertFalse(ok)
        self.assertIn("j", why)

    def test_not_run_and_base_red_pass_and_are_named(self):
        repo = Repo({"t.sh": "echo 'FAIL: test_a (m.C)'; exit 1\n"}, {"b.txt": "b"})
        ok, why = self.gate(repo, {"red": {"run": ["sh t.sh"]},
                                   "tool": {"run": ["x"], "needs": ["no-such-program-xyz"]}})
        self.assertTrue(ok, why)
        self.assertIn("base-red: red", why)
        self.assertIn("not-run: tool", why)

    def test_a_moved_head_or_base_is_refused(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        ok, why = self.gate(repo, {"j": {"run": ["true"]}}, head="c" * 40)
        self.assertFalse(ok)
        self.assertIn("head is", why)
        ok, why = self.gate(repo, {"j": {"run": ["true"]}}, base="c" * 40)
        self.assertFalse(ok)
        self.assertIn("base is now", why)


class Main(unittest.TestCase):
    def run_main(self, repo, argv, jobs):
        import contextlib
        import io
        from unittest import mock
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(repo.clone)
        out = io.StringIO()
        with mock.patch.object(lc.ghlib, "api", return_value=repo.pr()), \
                mock.patch.dict(lc.SETTINGS, {"ci_jobs": jobs}), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            lc.main(argv)
        return cm.exception.code, out.getvalue()

    def test_pass_exits_0(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        code, text = self.run_main(repo, ["1", "--out", os.path.join(tempfile.mkdtemp(), "r.json")],
                                   {"j": {"run": ["true"]}})
        self.assertEqual(code, 0)
        self.assertIn("pass     j", text)
        self.assertIn("local-ci: PASS", text)

    def test_fail_exits_1_and_names_the_log(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        code, text = self.run_main(repo, ["1"], {"j": {"run": ["exit 1"]}})
        self.assertEqual(code, 1)
        self.assertRegex(text, r"fail     j  log: \S+j-0-exit-1\.log")
        self.assertIn("local-ci: FAIL", text)

    def test_arguments_are_checked(self):
        import contextlib
        import io
        for argv in ([], ["--branch"], ["--issue", "3"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                lc.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)


class RunBranch(unittest.TestCase):
    def test_working_tree_counts_and_owned_files_fail(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        git(repo.clone, "checkout", "-q", "wp/1-x")
        # An untracked file: only the snapshot sees it.
        repo.write({"new.txt": "n"})
        body = "## Owned files\n\n- `new.txt`\n\n## Acceptance criteria\n"
        # The guard job needs GitHub (the labels of the issue): leave it out.
        result, out = lc.run_branch(repo.clone, 1, body, "main", jobs_arg="j",
                                    table=table(j={"run": ["test -f new.txt"]}),
                                    patterns=PATTERNS, timeout=5)
        self.assertEqual(result["jobs"]["j"], "pass")
        # b.txt is in the PR commit and not in the owned files.
        self.assertEqual(result["jobs"]["owned-files"], "fail")
        self.assertIn("b.txt", result["reasons"]["owned-files"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["branch"], "wp/1-x")
        # The real index and the branch stay as they were.
        self.assertEqual(git(repo.clone, "status", "--porcelain"), "?? new.txt")
        self.assertEqual(git(repo.clone, "rev-parse", "HEAD"), repo.head)

    def test_owned_files_pass(self):
        repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        git(repo.clone, "checkout", "-q", "wp/1-x")
        body = "## Owned files\n\n- `b.txt`\n\n## Acceptance criteria\n"
        result, _ = lc.run_branch(repo.clone, 1, body, "main", jobs_arg="j",
                                  table=table(j={"run": ["true"]}), patterns=PATTERNS, timeout=5)
        self.assertEqual(result["jobs"]["owned-files"], "pass")
        self.assertTrue(result["ok"])


class StrictRuns(unittest.TestCase):
    """A real run: the command sees the switch that the base branch decides."""

    def setUp(self):
        self.saved = lc.SETTINGS["testgate_env"]
        lc.SETTINGS["testgate_env"] = "GATE"
        self.repo = Repo({"a.txt": "a"}, {"b.txt": "b"})
        git(self.repo.clone, "push", "-q", "origin", "main:refs/heads/epic/e")

    def tearDown(self):
        lc.SETTINGS["testgate_env"] = self.saved

    def pr(self, base_ref):
        pr = self.repo.pr()
        pr["base"] = {"ref": base_ref}
        return pr

    def run_pr(self, base_ref, expect):
        t = table(j={"run": [f'test "$GATE" = {expect}']})
        result, out = lc.run_pr(self.repo.clone, self.pr(base_ref), jobs_arg="j", table=t,
                                patterns=PATTERNS, timeout=1)
        self.assertEqual(read_json(out)["strict"], result["strict"])
        return result

    def test_pr_into_main(self):
        r = self.run_pr("main", 1)
        self.assertEqual((r["jobs"]["j"], r["strict"]), ("pass", {"GATE": "1"}))
        self.assertEqual(self.run_pr("main", 0)["jobs"]["j"], "fail")

    def test_pr_into_an_epic_branch(self):
        r = self.run_pr("epic/e", 0)
        self.assertEqual((r["jobs"]["j"], r["strict"]), ("pass", {"GATE": "0"}))
        self.assertEqual(self.run_pr("epic/e", 1)["jobs"]["j"], "fail")

    def test_branch_mode_reads_the_base_too(self):
        git(self.repo.clone, "checkout", "-q", "wp/1-x")
        body = "## Owned files\n\n- `b.txt`\n\n## Acceptance criteria\n"
        result, _ = lc.run_branch(self.repo.clone, 1, body, "epic/e", jobs_arg="j",
                                  table=table(j={"run": ['test "$GATE" = 0']}),
                                  patterns=PATTERNS, timeout=5)
        self.assertEqual((result["jobs"]["j"], result["strict"]), ("pass", {"GATE": "0"}))

    def test_without_the_setting_the_result_says_so(self):
        lc.SETTINGS["testgate_env"] = ""
        t = table(j={"run": ['test -z "$GATE"']})
        result, _ = lc.run_pr(self.repo.clone, self.pr("epic/e"), jobs_arg="j", table=t,
                              patterns=PATTERNS, timeout=1)
        self.assertEqual((result["jobs"]["j"], result["strict"]), ("pass", {}))


class Snapshot(unittest.TestCase):
    def test_snapshot_keeps_index(self):
        d = tempfile.mkdtemp()
        git(d, "init", "-q")
        git(d, "commit", "-q", "--allow-empty", "-m", "i")
        with open(os.path.join(d, "new.txt"), "w") as f:
            f.write("x")
        sha = lc.snapshot(d)
        self.assertIn("new.txt", git(d, "show", "--name-only", "--format=", sha))
        self.assertEqual(git(d, "status", "--porcelain"), "?? new.txt")


class Report(unittest.TestCase):
    def test_lines(self):
        import contextlib
        import io
        result = {"ok": False, "jobs": {"test": "fail", "web": "not-run"},
                  "reasons": {"web": "npm is not installed", "merge": "conflict"},
                  "steps": [{"job": "test", "exit": 1, "log": "/tmp/x.log"}], "judge": ["p"]}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lc.report(result, "title", "/tmp/r.json")
        text = out.getvalue()
        self.assertIn("fail     test  log: /tmp/x.log", text)
        self.assertIn("not-run  web: npm is not installed", text)
        self.assertIn("fail     merge: conflict", text)
        self.assertIn("local-ci: FAIL", text)


if __name__ == "__main__":
    unittest.main()
