#!/usr/bin/env python3
"""Tests for l2-precheck.py and owned.py. No network.

    python3 -B scripts/agentic/test_l2_precheck.py
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import owned  # noqa: E402

spec = importlib.util.spec_from_file_location("l2", os.path.join(HERE, "l2-precheck.py"))
l2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(l2)

# Shaped like the Owned files of WP-142 (#618) and WP-140 (#622).
OWNED = """
- `internal/ratelimit/*` (new)
- `web/vite.config.ts`: `kit.csp`, enforced:
  ```
  default-src 'self'
  ```
  If a test shows that a directive needs more, add only that.
- `web/src/routes/login/new.server.test.ts` (new): the unit test. WP-136 owns `web/src/routes/login/+page.server.ts` and `page.server.test.ts`; this WP does not change them.
- `internal/service/post.go`, `internal/service/cluster.go`
- `docs/guide.md`: not owned.
- `features/`
- Tests for the above.
"""


def body(owned_text):
    return f"## Goal\ng\n## Owned files\n{owned_text}\n## Acceptance criteria\n- [ ] x\n"


class Parse(unittest.TestCase):
    def setUp(self):
        self.pats, self.prose, self.tests = owned.parse(OWNED)

    def test_paths(self):
        self.assertIn("internal/ratelimit/*", self.pats)
        self.assertIn("web/vite.config.ts", self.pats)
        self.assertIn("web/src/routes/login/new.server.test.ts", self.pats)
        self.assertNotIn("kit.csp", self.pats)

    def test_negated_sentence_owns_nothing(self):
        self.assertNotIn("web/src/routes/login/+page.server.ts", self.pats)
        self.assertNotIn("docs/guide.md", self.pats)

    def test_fence_and_sub_bullets_are_not_prose(self):
        self.assertEqual(self.prose, ["Tests for the above."])
        self.assertTrue(self.tests)

    def test_mixed_line_is_prose(self):
        _, prose, _ = owned.parse("- `web/src/lib/types.ts`, the web permission checklist\n")
        self.assertEqual(len(prose), 1)


class Owns(unittest.TestCase):
    pats, _, tests = owned.parse(OWNED)

    def owns(self, path):
        return owned.owns(path, self.pats, self.tests)

    def test_glob_and_folder(self):
        self.assertEqual(self.owns("internal/ratelimit/limiter.go"), "listed")
        self.assertEqual(self.owns("features/moderation/x.feature"), "listed")

    def test_test_partner(self):
        self.assertEqual(self.owns("internal/service/post_test.go"), "test of a listed file")
        self.assertEqual(self.owns("web/vite.config.test.ts"), "test of a listed file")

    def test_unowned(self):
        self.assertIsNone(self.owns("internal/service/user.go"))
        self.assertIsNone(self.owns("docs/guide.md"))

    def test_bare_name_matches_any_folder(self):
        self.assertTrue(owned.match("web/src/x/SiteHeader.svelte", "SiteHeader.svelte"))

    def test_test_needs_the_word_tests(self):
        self.assertIsNone(owned.owns("a/b_test.go", ["a/b.go"], False))

    def test_partner(self):
        self.assertEqual(owned.partner("a/page.server.test.ts"), "a/page.server.ts")
        self.assertEqual(owned.partner("a/x_test.go"), "a/x.go")
        self.assertEqual(owned.partner("a/test_x.py"), "a/x.py")
        self.assertIsNone(owned.partner("a/x.py"))


class CheckOwned(unittest.TestCase):
    def test_findings_without_prose(self):
        f, judge = l2.check_owned(["a/x.go", "b/y.go"], body("- `a/x.go`\n"))
        self.assertEqual(f, ["owned: b/y.go is not in the owned files"])
        self.assertEqual(judge, [])

    def test_prose_turns_findings_into_judgment(self):
        f, judge = l2.check_owned(["a/x.go", "b/y.go"], body("- `a/x.go`, the TangentWorker file\n"))
        self.assertEqual(f, [])
        self.assertEqual(len(judge), 2)

    def test_no_section(self):
        f, _ = l2.check_owned(["a"], "## Goal\nx")
        self.assertIn("no 'Owned files'", f[0])



class Overlap(unittest.TestCase):
    def test_same_file(self):
        f = l2.check_overlap({"a.py", "b.py"}, [(7, {"b.py"}), (8, {"c.py"})])
        self.assertEqual(f, ["overlap: #7 also changes b.py"])


class Closes(unittest.TestCase):
    titles = {5: "[WP-9] Thing", 6: "[WP-10] Other"}.get

    def test_good(self):
        self.assertEqual(l2.check_closes("[WP-9] Thing", "Closes #5\n\n## Summary", self.titles), [])

    def test_wrong_issue(self):
        self.assertEqual(len(l2.check_closes("[WP-9] Thing", "Closes #6\n", self.titles)), 1)

    def test_two_lines(self):
        self.assertEqual(len(l2.check_closes("[WP-9] Thing", "Closes #5\nCloses #6\n", self.titles)), 2)

    def test_keyword_in_text(self):
        f = l2.check_closes("[WP-9] Thing", "Closes #5\n\nThis also fixes #12.", self.titles)
        self.assertEqual(len(f), 1)
        self.assertEqual(l2.check_closes("[fix] X", "Refs #12\nIt fixes #12", self.titles)[0][:7], "closes:")

    def test_non_wp_may_close_nothing(self):
        self.assertEqual(l2.check_closes("[docs] X", "Refs #3\n", self.titles), [])


class Clauses(unittest.TestCase):
    def test_parentheses_inside_a_path(self):
        pats, _, _ = owned.parse("- `web/src/routes/(field)/+page.svelte` (the form only)\n")
        self.assertEqual(pats, ["web/src/routes/(field)/+page.svelte"])

    def test_negated_clause_keeps_the_rest(self):
        # WP-74: "new `spikes/x/` (its own module, so the app's `go.mod` does not change)"
        pats, _, _ = owned.parse("- new `spikes/x/` (its own module, so the app's `go.mod` does not change)\n")
        self.assertEqual(pats, ["spikes/x/"])

    def test_other_wp_owns(self):
        pats, _, _ = owned.parse("- `a/b.go`: one block. WP-139 (#621) owns `a/c.go`.\n")
        self.assertEqual(pats, ["a/b.go"])


class Range(unittest.TestCase):
    BODY = body("- `src/handler/*`\n")

    def test_clean(self):
        self.assertEqual(l2.check_range(["src/handler/a.py"], self.BODY), ([], []))

    def test_unowned(self):
        f, _ = l2.check_range(["src/handler/a.py", "README.md"], self.BODY)
        self.assertTrue(any("README.md" in x for x in f))


if __name__ == "__main__":
    unittest.main()
