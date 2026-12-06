#!/usr/bin/env python3
"""Tests for scripts/agentic/ghlib.py. No network.

    python3 -B scripts/agentic/test_ghlib.py
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402


class ClosingLines(unittest.TestCase):
    def test_two_leading_lines(self):
        body = "Closes #4\nCloses #5\n\n## Summary\nx\n"
        self.assertEqual(ghlib.closing_lines(body), [4, 5])

    def test_leading_blank_lines_and_trailing_space(self):
        self.assertEqual(ghlib.closing_lines("\n\nCloses #4  \nx"), [4])

    def test_list_on_one_line_is_not_a_closing_line(self):
        self.assertEqual(ghlib.closing_lines("Closes #12, #13\n"), [])

    def test_line_below_the_first_paragraph(self):
        self.assertEqual(ghlib.closing_lines("## Summary\nx\n\nCloses #7\n"), [])
        self.assertEqual(ghlib.closing_lines("Closes #5\n\nCloses #6"), [5])

    def test_no_body(self):
        self.assertEqual(ghlib.closing_lines(None), [])
        self.assertEqual(ghlib.closing_lines(""), [])


def freeze_issue(number, labels=("audit:freeze",), state="open", pr=False):
    item = {"number": number, "title": f"[Audit] wave-{number} merge freeze",
            "html_url": f"https://github.com/o/r/issues/{number}", "state": state,
            "labels": [{"name": l} for l in labels]}
    if pr:
        item["pull_request"] = {}
    return item


class Freeze(unittest.TestCase):
    def test_the_label_is_the_documented_one(self):
        self.assertEqual(ghlib.FREEZE_LABEL, "audit:freeze")

    def test_only_an_open_issue_with_the_label_is_a_freeze(self):
        issues = [freeze_issue(1), freeze_issue(2, labels=("audit",)),
                  freeze_issue(3, state="closed"), freeze_issue(4, pr=True),
                  freeze_issue(5, labels=("audit", "audit:freeze"))]
        self.assertEqual([f["number"] for f in ghlib.freezes_of(issues)], [1, 5])

    def test_a_freeze_names_its_issue(self):
        self.assertEqual(ghlib.freezes_of([freeze_issue(7)]), [
            {"number": 7, "title": "[Audit] wave-7 merge freeze",
             "url": "https://github.com/o/r/issues/7"}])

    def test_no_issues_no_freeze(self):
        self.assertEqual(ghlib.freezes_of([]), [])

    def test_open_freezes_asks_for_the_label_and_drops_a_pull_request(self):
        seen = []

        def pages(path):
            seen.append(path)
            return [freeze_issue(8), freeze_issue(9, pr=True)]
        with mock.patch.object(ghlib, "pages", pages):
            found = ghlib.open_freezes()
        self.assertEqual(seen, ["issues?state=open&labels=audit%3Afreeze"])
        self.assertEqual([f["number"] for f in found], [8])

    def test_a_failed_lookup_is_not_read_as_no_freeze(self):
        with mock.patch.object(ghlib, "pages", side_effect=SystemExit("gh api failed")):
            with self.assertRaises(SystemExit):
                ghlib.open_freezes()


class IssueText(unittest.TestCase):
    def test_section(self):
        body = "## Goal\ng\n\n## Depends on\n- #4\n\n### Owned files\n- a\n"
        self.assertEqual(ghlib.section(body, "Depends on").strip(), "- #4")
        self.assertEqual(ghlib.section(body, "owned files").strip(), "- a")
        self.assertIsNone(ghlib.section(body, "Out of scope"))
        self.assertIsNone(ghlib.section(None, "Goal"))

    def test_title_id(self):
        self.assertEqual(ghlib.title_id("[wp-213] Scripts"), "WP-213")
        self.assertEqual(ghlib.title_id("[Auth-26t] x"), "AUTH-26T")
        self.assertIsNone(ghlib.title_id("Scripts [WP-213]"))


class Repo(unittest.TestCase):
    def test_repo_is_set(self):
        self.assertRegex(ghlib.REPO, r"^[\w.-]+/[\w.-]+$")


if __name__ == "__main__":
    unittest.main()
