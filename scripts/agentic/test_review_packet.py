#!/usr/bin/env python3
"""Tests for scripts/agentic/review-packet.py. No network: they call the pure functions.

    python3 -B scripts/agentic/test_review_packet.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("review_packet", os.path.join(HERE, "review-packet.py"))
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)

PR = {"title": "[WP-1] Thing", "body": "Closes #5\n\nBody text"}
ISSUE = {"number": 5, "title": "[WP-1] Thing", "body": "Issue body"}
COMMENTS = [{"user": {"login": "bob"}, "body": "Orchestrator note: x"}]


def packet(ci=("green", "3 check runs green"), issue=ISSUE, comments=COMMENTS):
    return rp.render(PR, "diff --git a/x b/x\n", issue, comments, ["a.go", "b.go"], ci)


class RenderTest(unittest.TestCase):
    def test_four_headings_in_order(self):
        text = packet()
        heads = ["## 1. Pull request", "## 2. Issue", "## 3. Changed files", "## 4. CI"]
        pos = [text.index(h) for h in heads]
        self.assertEqual(pos, sorted(pos))

    def test_contents(self):
        text = packet()
        for want in ["[WP-1] Thing", "Body text", "diff --git a/x b/x", "#5 [WP-1] Thing",
                     "Issue body", "Orchestrator note: x", "- a.go", "- b.go"]:
            self.assertIn(want, text)

    def test_no_closing_line(self):
        self.assertIn("no leading `Closes #N`", packet(issue=None, comments=[]))

    def test_no_git_log_or_reviews(self):
        text = packet().lower()
        self.assertNotIn("git log", text)
        self.assertNotIn("review:l1", text)


class CITest(unittest.TestCase):
    def test_green(self):
        self.assertTrue(rp.ci_text("green", "ok").startswith("CI: green"))

    def test_red_names_checks(self):
        self.assertIn("test (failure)", rp.ci_text("red", "failed: test (failure)"))

    def test_pending(self):
        self.assertTrue(rp.ci_text("pending", "still running: test").startswith("CI: pending"))

    def test_out_of_minutes(self):
        self.assertEqual(rp.ci_text("out-of-minutes", "x"), "CI: not run (out of minutes)")

    def test_none_reads_pending(self):
        self.assertIn("pending", rp.ci_text("none", "no check runs"))

    def test_ci_state_reused(self):
        runs = [{"name": "t", "status": "completed", "conclusion": "failure"}]
        state = rp.ghlib.ci_state(runs, ["Payments have failed"])
        self.assertEqual(state[0], "out-of-minutes")


if __name__ == "__main__":
    unittest.main()
