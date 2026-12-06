#!/usr/bin/env python3
"""Tests for scripts/agentic/decisions.py. No network.

    python3 -B scripts/agentic/test_decisions.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("decisions", os.path.join(HERE, "decisions.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

REPO = "https://api.github.com/repos/o/r/issues/"


def comment(n, body, at="2026-11-20T10:00:00Z"):
    return {"issue_url": REPO + str(n), "body": body, "created_at": at,
            "html_url": f"https://github.com/o/r/issues/{n}#c"}


class Parse(unittest.TestCase):
    def test_general_form(self):
        self.assertEqual(dc.parse("Decision: relabel. haiku failed twice, now sonnet."),
                         ("relabel", "haiku failed twice, now sonnet."))

    def test_kind_is_lower_case(self):
        self.assertEqual(dc.parse("Decision: Fix-Round. x")[0], "fix-round")

    def test_known_forms(self):
        self.assertEqual(dc.parse("Scope granted: `a.go`. needed")[0], "scope-grant")
        self.assertEqual(dc.parse("Scope denied: `a.go`. not needed")[0], "scope-deny")
        self.assertEqual(dc.parse("needs-L2 added: L1: concurrency.")[0], "needs-l2")
        self.assertEqual(dc.parse("**Orchestrator note:** use the join")[0], "note")

    def test_leading_blank_lines(self):
        self.assertEqual(dc.parse("\n\nDecision: other. x")[0], "other")

    def test_only_the_first_line(self):
        self.assertIsNone(dc.parse("Thanks.\nDecision: other. x"))

    def test_review_comment_is_no_decision(self):
        self.assertIsNone(dc.parse("<!-- review:L1 verdict=approve -->\nok"))
        self.assertIsNone(dc.parse(None))

    def test_decision_without_kind_is_no_match(self):
        self.assertIsNone(dc.parse("Decision: we merge it"))


class Collect(unittest.TestCase):
    def test_since_and_order(self):
        cs = [comment(5, "Decision: other. late", "2026-11-21T00:00:00Z"),
              comment(4, "Decision: other. early", "2026-11-20T00:00:00Z"),
              comment(3, "Decision: other. too old", "2026-11-01T00:00:00Z"),
              comment(2, "just a comment", "2026-11-22T00:00:00Z")]
        got = dc.collect(cs, "2026-11-10T00:00:00Z")
        self.assertEqual([d["number"] for d in got], [4, 5])

    def test_report_groups_by_kind(self):
        got = dc.collect([comment(4, "Scope granted: `x`. y"),
                          comment(5, "Decision: relabel. z")], "2026-01-01T00:00:00Z")
        text = dc.report(got)
        self.assertIn("## relabel (1)", text)
        self.assertIn("## scope-grant (1)", text)
        self.assertIn("#4: `x`. y", text)

    def test_empty_report(self):
        self.assertEqual(dc.report([]), "no decisions")


class Summary(unittest.TestCase):
    def test_counts_most_first(self):
        got = dc.collect([comment(1, "Decision: relabel. a"), comment(2, "Decision: retry. b"),
                          comment(3, "Decision: retry. c")], "2026-01-01T00:00:00Z")
        self.assertEqual(dc.summary(got), "Decisions: 3 (retry 2, relabel 1)")

    def test_none(self):
        self.assertEqual(dc.summary([]), "Decisions: none recorded")


class Since(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(dc.since_arg("2026-11-02"), "2026-11-02T00:00:00Z")
        self.assertEqual(dc.since_arg("2026-11-02T09:30"), "2026-11-02T09:30:00Z")
        self.assertRegex(dc.since_arg(None), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_bad_form_exits(self):
        with self.assertRaises(SystemExit):
            dc.since_arg("last week")


if __name__ == "__main__":
    unittest.main()
