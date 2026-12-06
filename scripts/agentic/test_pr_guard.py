#!/usr/bin/env python3
"""Tests for pr-guard.py. No network.

    python3 -B scripts/agentic/test_pr_guard.py
"""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import owned  # noqa: E402

spec = importlib.util.spec_from_file_location("guard", os.path.join(HERE, "pr-guard.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

DIFF = """diff --git a/internal/x/a_test.go b/internal/x/a_test.go
--- a/internal/x/a_test.go
+++ b/internal/x/a_test.go
@@ -1,3 +1,3 @@
-func TestOld(t *testing.T) {
+func TestNew(t *testing.T) {
+\tt.Skip("later")
diff --git a/internal/x/gone_test.go b/internal/x/gone_test.go
--- a/internal/x/gone_test.go
+++ /dev/null
@@ -1 +0,0 @@
-func TestGone(t *testing.T) {
"""


def wp(owned_text, extra=""):
    return f"## Goal\ng\n## Owned files\n{owned_text}\n## Acceptance criteria\n- [ ] x\n{extra}"


def entry(added=(), removed=()):
    return {"added": list(added), "removed": list(removed)}


class ParseDiff(unittest.TestCase):
    def test_lines_and_deleted_file(self):
        d = g.parse_diff(DIFF)
        self.assertEqual(d["internal/x/a_test.go"]["removed"], ["func TestOld(t *testing.T) {"])
        self.assertEqual(len(d["internal/x/a_test.go"]["added"]), 2)
        self.assertEqual(d["internal/x/gone_test.go"]["removed"], ["func TestGone(t *testing.T) {"])


class Owned(unittest.TestCase):
    def test_listed_partner_and_folder(self):
        body = wp("- `internal/x/a.go` and its tests\n- `web/src/lib/y.ts`\n")
        files = {"internal/x/a.go", "internal/x/a_test.go", "web/src/lib/y.test.ts"}
        self.assertEqual(g.rule_owned(files, body), [])

    def test_unlisted_test(self):
        body = wp("- `internal/x/a.go`\n- Tests for the above\n")
        self.assertEqual(len(g.rule_owned({"internal/x/a.go", "internal/z/b_test.go"}, body)), 1)

    def test_test_of_a_changed_file(self):
        # Prose owned files plus "Tests for the above".
        body = wp("- the memory post repository\n- Tests for the above\n")
        files = {"internal/repository/memory/post.go", "internal/repository/memory/post_test.go"}
        self.assertEqual(g.rule_owned(files, body), [])

    def test_ci_and_claude_need_a_path(self):
        body = wp("- `internal/x/a.go`\n- the CI workflow\n")
        self.assertEqual(len(g.rule_owned({".github/workflows/ci.yml"}, body)), 1)
        body = wp("- `.github/workflows/ci.yml`: one step\n")
        self.assertEqual(g.rule_owned({".github/workflows/ci.yml"}, body), [])


    def test_kit_files_need_a_path(self):
        body = wp("- `internal/x/a.go`\n- `owned.py`\n")
        self.assertEqual(len(g.rule_owned({"scripts/agentic/owned.py"}, body)), 1)
        body = wp("- `scripts/agentic/pr-guard.py`: one rule\n")
        self.assertEqual(g.rule_owned({"scripts/agentic/pr-guard.py"}, body), [])

    def test_python_test_partner(self):
        body = wp("- `pkg/a.py`\n- Tests for the above\n")
        self.assertEqual(g.rule_owned({"pkg/a.py", "pkg/test_a.py"}, body), [])


class Skip(unittest.TestCase):
    def test_added_skip_fails(self):
        d = {"a_test.go": entry(['\tt.Skip("later")']), "w/x.test.ts": entry(["it.skip('a', () => {})"])}
        self.assertEqual(len(g.rule_skip(d, wp(""))), 2)

    def test_named_in_issue_or_not_a_test(self):
        d = {"a_test.go": entry(['\tt.Skipf("no docker: %v", err)'])}
        self.assertEqual(g.rule_skip(d, wp("", "Skip with `t.Skipf` when Docker is absent.")), [])
        self.assertEqual(g.rule_skip({"a.go": entry(['t.Skip("x")'])}, None), [])

    def test_python_skips(self):
        d = {"tests/test_a.py": entry(["@pytest.mark.skip(reason='x')", "@unittest.skip('y')"])}
        self.assertEqual(len(g.rule_skip(d, None)), 2)


class Contract(unittest.TestCase):
    def setUp(self):
        self.saved = g.CONTRACT
        g.CONTRACT = g.re.compile(r"^src/contracts/[^/]+\.py$")

    def tearDown(self):
        g.CONTRACT = self.saved

    def test_needs_the_label_and_names_the_file(self):
        files = {"src/contracts/post.py", "src/service/post.py"}
        f = g.rule_contract(files, {"wp"})
        self.assertEqual(len(f), 1)
        self.assertIn("src/contracts/post.py", f[0])
        self.assertEqual(g.rule_contract(files, {"wp", "contract"}), [])

    def test_check_runs_it_on_any_closed_issue(self):
        d = {"src/contracts/dto.py": entry(["x = 1"])}
        self.assertEqual(len(g.check(d, wp("- `src/contracts/dto.py`"), {"wp"})), 1)
        self.assertEqual(len(g.check(d, None, {"bug"})), 1)
        self.assertEqual(g.check(d, None), [])
        self.assertEqual(g.check(d, wp("- `src/contracts/dto.py`"), {"wp", "contract"}), [])

    def test_no_contract_setting_means_no_contract(self):
        g.CONTRACT = self.saved
        self.assertEqual(g.rule_contract({"anything.py"}, set()), [])


class Epic(unittest.TestCase):
    """Rule 4 (process section 8.4)."""

    def setUp(self):
        self.saved = g.EPIC_PROTECTED
        g.EPIC_PROTECTED = g.re.compile(r"(?:^features/)|(?:^tests/)|(?:^\.github/)")

    def tearDown(self):
        g.EPIC_PROTECTED = self.saved

    FILES = {"features/a.feature", "tests/test_a.py", "src/a.py", ".github/x.yml"}

    def test_only_a_test_branch_changes_a_protected_path(self):
        f = g.rule_epic(self.FILES, "epic/mod", "wp/mod-5")
        self.assertEqual(len(f), 3)
        self.assertTrue(all(x.startswith("epic:") and "epic/mod" in x for x in f))
        self.assertFalse(any("src/a.py" in x for x in f))
        self.assertEqual(g.rule_epic(self.FILES, "epic/mod", "test/mod-4"), [])

    def test_other_bases_are_free(self):
        self.assertEqual(g.rule_epic(self.FILES, "main", "wp/9-x"), [])
        self.assertEqual(g.rule_epic(self.FILES, "release/1", "wp/9-x"), [])

    def test_an_epic_prefix_is_a_prefix_not_a_substring(self):
        self.assertEqual(g.rule_epic(self.FILES, "wp/epic/x", "wp/9"), [])
        self.assertEqual(len(g.rule_epic(self.FILES, "epic/", "wp/9")), 3)

    def test_no_setting_means_no_rule(self):
        g.EPIC_PROTECTED = g.re.compile(g.NEVER)
        self.assertEqual(g.rule_epic(self.FILES, "epic/mod", "wp/mod-5"), [])

    def test_check_runs_it_with_or_without_a_wp(self):
        d = {"features/a.feature": entry(["Feature: x"])}
        self.assertEqual(len(g.check(d, None, None, "epic/m", "wp/5")), 1)
        self.assertEqual(len(g.check(d, wp("- `features/a.feature`"), {"wp"}, "epic/m", "wp/5")), 1)
        self.assertEqual(g.check(d, wp("- `features/a.feature`"), {"wp"}, "epic/m", "test/m-1"), [])

    def test_epic_into_main_skips_every_rule(self):
        d = g.parse_diff(DIFF)
        self.assertNotEqual(g.check(d, None, None, "main", "wp/9"), [])
        self.assertEqual(g.check(d, None, None, "main", "epic/auth"), [])
        # Into another epic it is a PR like any other.
        self.assertNotEqual(g.check(d, None, None, "epic/b", "epic/a"), [])

    def test_protected_path_needs_an_owner_like_a_test_file(self):
        # features/ is no test file by `test_files`. Rule 1 still asks for an owner.
        d = {"features/a.feature": entry(["Feature: x"])}
        self.assertEqual(len(g.rule_owned(set(d), wp("- `src/a.py`\n"))), 1)
        self.assertEqual(g.rule_owned(set(d), wp("- `features/a.feature`\n")), [])
        g.EPIC_PROTECTED = g.re.compile(g.NEVER)
        self.assertEqual(g.rule_owned(set(d), wp("- `src/a.py`\n")), [])


class TestGate(unittest.TestCase):
    """Rule 5 (process section 8.3, rule 4)."""

    def setUp(self):
        self.saved = g.GATE_FILE
        g.GATE_FILE = "testgate.txt"

    def tearDown(self):
        g.GATE_FILE = self.saved

    def gate(self, added=(), removed=()):
        return {"testgate.txt": entry(added, removed)}

    def test_gate_ids(self):
        self.assertEqual(g.gate_ids(["A-1", "  B-2  # note", "# only a comment", "", "A-1"]), {"A-1", "B-2"})

    def test_own_id_passes(self):
        self.assertEqual(g.rule_testgate(self.gate(["A-8"]), wp(""), "[A-8] Do it"), [])

    def test_another_id_fails(self):
        f = g.rule_testgate(self.gate(["A-8", "A-9"]), wp(""), "[A-8] Do it")
        self.assertEqual(len(f), 1)
        self.assertIn("adds A-9", f[0])
        self.assertIn("A-8", f[0])

    def test_the_id_must_match_the_title_in_case(self):
        # The helper matches exactly, so "a-8" would not enable the tests of A-8.
        f = g.rule_testgate(self.gate(["a-8"]), wp(""), "[A-8] Do it")
        self.assertEqual(len(f), 1)
        self.assertIn("adds a-8", f[0])

    def test_comment_and_blank_lines_add_no_id(self):
        d = self.gate(["# a note", "", "A-8  # mine"])
        self.assertEqual(g.rule_testgate(d, wp(""), "[A-8] Do it"), [])

    def test_removing_an_id_fails_unless_the_issue_names_it(self):
        d = self.gate(removed=["A-3"])
        f = g.rule_testgate(d, wp(""), "[A-8] Do it")
        self.assertEqual(len(f), 1)
        self.assertIn("drops A-3", f[0])
        self.assertEqual(g.rule_testgate(d, wp("", "Remove A-3 from the gate."), "[A-8] Do it"), [])

    def test_a_moved_line_is_neither_added_nor_dropped(self):
        d = self.gate(added=["A-3", "A-8"], removed=["A-3"])
        self.assertEqual(g.rule_testgate(d, wp(""), "[A-8] Do it"), [])

    def test_no_title_skips_the_added_half_only(self):
        d = self.gate(added=["A-9"], removed=["A-3"])
        f = g.rule_testgate(d, wp(""), None)
        self.assertEqual(len(f), 1)
        self.assertIn("drops A-3", f[0])
        # A title with no [ID] says nothing about the added half either.
        self.assertEqual(len(g.rule_testgate(d, wp(""), "no id here")), 1)

    def test_title_id_may_follow_blanks(self):
        self.assertEqual(g.rule_testgate(self.gate(["A-8"]), wp(""), "  [A-8] Do it"), [])

    def test_file_not_in_the_diff_or_no_setting(self):
        self.assertEqual(g.rule_testgate({"a.py": entry(["x"])}, wp(""), "[A-8] x"), [])
        g.GATE_FILE = ""
        self.assertEqual(g.rule_testgate({"": entry(["A-9"])}, wp(""), "[A-8] x"), [])

    def test_check_runs_it_on_a_wp_pr_only(self):
        d = self.gate(["A-9"])
        self.assertEqual(len(g.check(d, wp(""), {"wp"}, "epic/m", "wp/m-8", "[A-8] x")), 1)
        self.assertEqual(g.check(d, None, None, "epic/m", "wp/m-8", "[A-8] x"), [])


class GateSkip(unittest.TestCase):
    """The gate's own skip passes rule 2 (process section 8.3)."""

    def setUp(self):
        self.saved = g.GATE_SKIP
        g.GATE_SKIP = "testgate:"

    def tearDown(self):
        g.GATE_SKIP = self.saved

    def test_gate_skip_passes_and_another_skip_fails(self):
        d = {"tests/gate.py": entry(['    raise unittest.SkipTest("testgate: A-1 is off")']),
             "tests/test_a.py": entry(["@unittest.skip('later')"])}
        f = g.rule_skip(d, None)
        self.assertEqual(len(f), 1)
        self.assertIn("tests/test_a.py", f[0])

    def test_the_exception_is_per_line_not_per_file(self):
        d = {"tests/test_a.py": entry(['x = "testgate:"', "@unittest.skip('later')"])}
        self.assertEqual(len(g.rule_skip(d, None)), 1)

    def test_a_skip_call_that_carries_the_message_passes(self):
        # The skip pattern must match the line, or there is nothing to excuse.
        d = {"a_test.go": entry(['\tt.Skipf("testgate: %s is not in the gate", wp)'])}
        self.assertEqual(g.rule_skip(d, None), [])

    def test_no_setting_no_exception(self):
        g.GATE_SKIP = ""
        d = {"a_test.go": entry(['\tt.Skipf("testgate: %s", wp)'])}
        self.assertEqual(len(g.rule_skip(d, None)), 1)


class Main(unittest.TestCase):
    """main() on a real repository: the title reaches rule 5 from the
    environment and from --title, and a PR into an epic reads the branches."""

    def setUp(self):
        self.old = {k: getattr(g, k) for k in ("GATE_FILE", "EPIC_PROTECTED")}
        g.GATE_FILE = "testgate.txt"
        g.EPIC_PROTECTED = g.re.compile(r"^features/")
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.write("testgate.txt", "# gate\nA-1\n")
        self.write("src/a.py", "x = 1\n")
        self.git("add", ".")
        self.base = self.commit("base")
        self.write("testgate.txt", "# gate\nA-1\nA-2\n")
        self.write("features/a.feature", "Feature: a\n")
        self.git("add", ".")
        self.head = self.commit("head")
        self.issue = {"labels": [{"name": "wp"}], "body": wp("- `testgate.txt`\n- `features/a.feature`\n")}
        self.saved_api = g.ghlib.api
        g.ghlib.api = lambda path, *a, **k: self.issue
        self.env = {k: os.environ.pop(k, None) for k in ("PR_BODY", "PR_TITLE", "GITHUB_ACTIONS")}
        os.environ["PR_BODY"] = "Closes #7"

    def tearDown(self):
        g.ghlib.api = self.saved_api
        for k, v in self.env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        for k, v in self.old.items():
            setattr(g, k, v)
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, path, text):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def commit(self, msg):
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def run_guard(self, base_ref, head_ref, *extra):
        argv = ["pr-guard.py", "--base", self.base, "--head", self.head,
                "--base-ref", base_ref, "--head-ref", head_ref, *extra]
        out, code = io.StringIO(), 0
        old = sys.argv
        sys.argv = argv
        try:
            with contextlib.redirect_stdout(out):
                g.main()
        except SystemExit as e:
            code = e.code
        finally:
            sys.argv = old
        return code, out.getvalue()

    def test_title_from_the_environment(self):
        os.environ["PR_TITLE"] = "[A-1] Own id is A-1"
        code, out = self.run_guard("main", "wp/a-1")
        self.assertEqual(code, 1)
        self.assertIn("testgate: testgate.txt adds A-2, but the PR title names A-1", out)
        os.environ["PR_TITLE"] = "[A-2] Own id"
        self.assertEqual(self.run_guard("main", "wp/a-2")[0], 0)

    def test_the_title_option_beats_the_environment(self):
        os.environ["PR_TITLE"] = "[A-1] wrong"
        self.assertEqual(self.run_guard("main", "wp/a-2", "--title", "[A-2] right")[0], 0)

    def test_no_title_skips_the_added_half(self):
        self.assertEqual(self.run_guard("main", "wp/a-2")[0], 0)

    def test_the_epic_rule_reads_the_branches(self):
        os.environ["PR_TITLE"] = "[A-2] x"
        code, out = self.run_guard("epic/m", "wp/a-2")
        self.assertEqual(code, 1)
        self.assertIn("epic: only a test/* branch may change features/a.feature on a PR into epic/m", out)
        self.assertEqual(self.run_guard("epic/m", "test/m-4")[0], 0)

    def test_an_epic_pr_into_main_passes(self):
        os.environ["PR_TITLE"] = "[Epic] Merge epic/m"
        code, out = self.run_guard("main", "epic/m")
        self.assertEqual(code, 0, out)


class Check(unittest.TestCase):
    def test_non_wp_skips_owned_only(self):
        f = g.check({"a_test.go": entry(['t.Skip("x")'])}, None)
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].startswith("skip:"))


class Bytecode(unittest.TestCase):
    def test_pyc_fails(self):
        f = g.check({"scripts/x.pyc": entry()}, None)
        self.assertEqual(len(f), 1)
        self.assertIn("git rm --cached scripts/x.pyc", f[0])

    def test_pycache_part_fails(self):
        f = g.check({"scripts/__pycache__/x.data": entry()}, wp("- `a.go`\n"))
        self.assertTrue(any(x.startswith("bytecode:") for x in f))

    def test_non_wp_pr_fails(self):
        f = g.check({"a/b.pyc": entry()}, None, set(), "main", "fix/x")
        self.assertEqual(len(f), 1)

    def test_epic_branches_fail(self):
        self.assertEqual(len(g.check({"a.pyc": entry()}, None, None, "epic/e", "wp/1")), 1)
        self.assertEqual(len(g.check({"a.pyc": entry()}, None, None, "main", "epic/e")), 1)

    def test_neither_passes(self):
        self.assertEqual(g.check({"scripts/pycache.py": entry(["x"])}, None), [])

    def test_deletion_passes(self):
        self.assertEqual(g.check({"a.pyc": entry(removed=["x"])}, None, deleted={"a.pyc"}), [])


if __name__ == "__main__":
    unittest.main()
