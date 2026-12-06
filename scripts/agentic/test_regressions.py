#!/usr/bin/env python3
"""Tests for scripts/agentic/regressions.py. No network: stored fixtures.

    python3 -B scripts/agentic/test_regressions.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("regressions", os.path.join(HERE, "regressions.py"))
rg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rg)


def issue(n, title="bug", body="", labels=(), at="2026-11-10T10:00:00Z"):
    return {"number": n, "title": title, "body": body, "created_at": at,
            "labels": [{"name": lb} for lb in labels]}


def pr(n, body, merged="2026-11-05T10:00:00Z"):
    return {"number": n, "title": f"pr {n}", "body": body, "merged_at": merged}


L2 = [{"created_at": "2026-11-05T11:00:00Z", "body": "<!-- review:L2 verdict=approve -->\nok"}]


class Lines(unittest.TestCase):
    def test_two_lines(self):
        body = "Text\nRegression of #10\nRegression of #11\nmore\n"
        self.assertEqual(rg.regression_lines(body), [10, 11])

    def test_inside_a_sentence_is_no_match(self):
        self.assertEqual(rg.regression_lines("This is a regression of #12 in prose."), [])
        self.assertEqual(rg.regression_lines("- regression of #12"), [])

    def test_none_body(self):
        self.assertEqual(rg.regression_lines(None), [])


class Report(unittest.TestCase):
    def setUp(self):
        self.issues = {
            1: issue(1, "[WP-1] a", labels=("wp", "model:sonnet", "effort:low", "needs-L2"),
                     at="2026-10-01T00:00:00Z"),
            2: issue(2, "[WP-2] b", labels=("wp", "model:haiku"), at="2026-10-01T00:00:00Z"),
            50: issue(50, "bug A", body="Regression of #10\n"),
            51: issue(51, "bug B", body="Regression of #11\nRegression of #20\n"),
            52: issue(52, "bug C", body="Regression of #1\nRegression of #12\nRegression of #99\n"),
            53: issue(53, "old", body="Regression of #10\n", at="2026-09-01T00:00:00Z"),
        }
        self.merged = [pr(10, "Closes #1\n"), pr(11, "Closes #2\n"), pr(20, "Closes #2\n")]
        self.rep = rg.collect(self.issues, self.merged, {12}, "2026-11-01",
                              lambda n: L2 if n == 10 else [])

    def test_rows(self):
        rows = {r["pr"]: r for r in self.rep["rows"]}
        self.assertEqual(sorted(rows), [10, 11, 20])
        self.assertEqual(rows[10]["wp"], "WP-1")
        self.assertEqual((rows[10]["model"], rows[10]["effort"]), (["model:sonnet"], ["effort:low"]))
        self.assertTrue(rows[10]["needs_L2"])
        self.assertTrue(rows[10]["l2_ran"])
        self.assertEqual(rows[10]["issues"], [50])
        self.assertFalse(rows[11]["l2_ran"])

    def test_since_excludes_old_issue(self):
        self.assertNotIn(53, [i for r in self.rep["rows"] for i in r["issues"]])

    def test_totals(self):
        t = self.rep["totals"]
        self.assertEqual(t["needs_L2"], {"regressions": 1, "merged_wp_prs": 1})
        self.assertEqual(t["no_needs_L2"], {"regressions": 2, "merged_wp_prs": 2})

    def test_warnings_and_goes_on(self):
        w = "\n".join(self.rep["warnings"])
        self.assertIn("#52: Regression of #1 names an issue", w)
        self.assertIn("#52: Regression of #12 names an open PR", w)
        self.assertIn("#52: Regression of #99 names an unknown number", w)
        self.assertEqual(len(self.rep["warnings"]), 3)
        self.assertIn("warning:", rg.table(self.rep))


if __name__ == "__main__":
    unittest.main()
