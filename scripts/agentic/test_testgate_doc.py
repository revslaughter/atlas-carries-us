#!/usr/bin/env python3
"""Tests for the Python example in docs/agentic/testgate.md. No network. The
test extracts the code block from the page and runs it, so the page cannot
drift from working code. It also checks that the helper and pr-guard.py read
the gate file the same way.

    python3 -B scripts/agentic/test_testgate_doc.py
"""
import importlib.util
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DOC = os.path.join(os.path.dirname(os.path.dirname(HERE)), "docs", "agentic", "testgate.md")

spec = importlib.util.spec_from_file_location("guard", os.path.join(HERE, "pr-guard.py"))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

GATE_TEXT = """# Work packages whose tests run.
Mod-4
  Mod-5   # sign-up
# Mod-6 is off

Mod-7#glued
mod-8
"""


def blocks():
    with open(DOC, encoding="utf-8") as f:
        return re.findall(r"```python\n(.*?)```", f.read(), re.S)


def helper_source():
    found = [b for b in blocks() if "def require(" in b]
    if len(found) != 1:
        raise AssertionError(f"the page must hold one helper block, found {len(found)}")
    return found[0]


class Page(unittest.TestCase):
    def test_every_python_block_parses_for_python_39(self):
        import ast
        for b in blocks():
            ast.parse(b, feature_version=(3, 9))

    def test_the_helper_block_is_unique(self):
        self.assertIn("class SignUp", "\n".join(blocks()))
        helper_source()

    def test_the_page_names_the_settings_it_uses(self):
        with open(DOC, encoding="utf-8") as f:
            text = f.read()
        for key in ("epic_protected", "testgate_file", "testgate_skip", "testgate_env"):
            self.assertIn(key, text)
        self.assertIn("TESTGATE_STRICT", text)


class Helper(unittest.TestCase):
    """Runs the code of the page in a temporary repository: tests/testgate.py
    and testgate.txt one folder above."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.tmp.name, "tests"))
        self.path = os.path.join(self.tmp.name, "tests", "testgate.py")
        with open(self.path, "w") as f:
            f.write(helper_source())
        self.saved = os.environ.pop("TESTGATE_STRICT", None)

    def tearDown(self):
        os.environ.pop("TESTGATE_STRICT", None)
        if self.saved is not None:
            os.environ["TESTGATE_STRICT"] = self.saved
        self.tmp.cleanup()

    def gate(self, text):
        with open(os.path.join(self.tmp.name, "testgate.txt"), "w") as f:
            f.write(text)

    def load(self):
        # A fresh module each time: the helper caches the file.
        spec = importlib.util.spec_from_file_location("testgate_under_test", self.path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_a_listed_id_runs(self):
        self.gate(GATE_TEXT)
        self.load().require("Mod-4")

    def test_an_unlisted_id_skips_with_the_gate_message(self):
        self.gate(GATE_TEXT)
        with self.assertRaises(unittest.SkipTest) as e:
            self.load().require("Mod-9")
        self.assertTrue(str(e.exception).startswith("testgate:"), str(e.exception))
        self.assertIn("Mod-9", str(e.exception))
        self.assertIn("testgate.txt", str(e.exception))

    def test_ids_match_exactly(self):
        self.gate(GATE_TEXT)
        mod = self.load()
        for off in ("mod-4", "MOD-4", "Mod-6", "Mod-8x", "Mod-"):
            with self.assertRaises(unittest.SkipTest, msg=off):
                mod.require(off)
        mod.require("mod-8")

    def test_comments_blank_lines_and_trailing_text(self):
        self.gate(GATE_TEXT)
        self.assertEqual(self.load().enabled(), {"Mod-4", "Mod-5", "Mod-7", "mod-8"})

    def test_a_missing_gate_file_fails_and_does_not_skip(self):
        mod = self.load()
        with self.assertRaises(OSError):
            mod.require("Mod-4")
        try:
            mod.require("Mod-4")
        except unittest.SkipTest:
            self.fail("a missing gate file skipped the test")
        except OSError:
            pass

    def test_strict_mode_opens_every_gate_even_without_a_file(self):
        os.environ["TESTGATE_STRICT"] = "1"
        self.load().require("Mod-99")
        self.gate("")
        self.load().require("Mod-99")

    def test_only_one_opens_strict_mode(self):
        self.gate("")
        for v in ("0", "", "true", "11"):
            os.environ["TESTGATE_STRICT"] = v
            with self.assertRaises(unittest.SkipTest, msg=v):
                self.load().require("Mod-4")

    def test_the_file_is_found_from_the_helper_not_the_working_folder(self):
        self.gate("Mod-4\n")
        mod = self.load()
        cwd = os.getcwd()
        other = tempfile.mkdtemp()
        try:
            os.chdir(other)
            mod.require("Mod-4")
        finally:
            os.chdir(cwd)
            os.rmdir(other)

    def test_the_file_is_read_once(self):
        self.gate("Mod-4\n")
        mod = self.load()
        mod.require("Mod-4")
        self.gate("")
        mod.require("Mod-4")

    def test_enabled_returns_a_copy(self):
        self.gate("Mod-4\n")
        mod = self.load()
        mod.enabled().add("Mod-9")
        self.assertEqual(mod.enabled(), {"Mod-4"})


class SameFormatAsTheGuard(unittest.TestCase):
    def test_the_guard_reads_the_ids_the_helper_reads(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "tests"))
        path = os.path.join(tmp.name, "tests", "testgate.py")
        with open(path, "w") as f:
            f.write(helper_source())
        with open(os.path.join(tmp.name, "testgate.txt"), "w") as f:
            f.write(GATE_TEXT)
        spec = importlib.util.spec_from_file_location("testgate_same", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.enabled(), guard.gate_ids(GATE_TEXT.splitlines()))


class WithTheGuard(unittest.TestCase):
    """The skip line of the example against rule 2 of the guard."""

    LINE = [l for l in helper_source().splitlines() if "SkipTest(" in l][0]

    def setUp(self):
        self.saved = guard.GATE_SKIP, guard.SKIP
        self.diff = {"tests/testgate.py": {"added": [self.LINE], "removed": []}}

    def tearDown(self):
        guard.GATE_SKIP, guard.SKIP = self.saved

    def test_the_default_skips_do_not_match_it(self):
        guard.GATE_SKIP = ""
        self.assertEqual(guard.rule_skip(self.diff, None), [])

    def test_a_skips_pattern_that_matches_it_is_excused_by_the_setting(self):
        guard.SKIP = re.compile(r"\bunittest\.SkipTest\(")
        guard.GATE_SKIP = ""
        self.assertEqual(len(guard.rule_skip(self.diff, None)), 1)
        guard.GATE_SKIP = "testgate:"
        self.assertEqual(guard.rule_skip(self.diff, None), [])


if __name__ == "__main__":
    unittest.main()
