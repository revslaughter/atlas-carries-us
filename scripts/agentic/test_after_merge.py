#!/usr/bin/env python3
"""Tests for scripts/agentic/after-merge.py. No network: a stub replaces `gh`.

    python3 -B scripts/agentic/test_after_merge.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("after_merge", os.path.join(HERE, "after-merge.py"))
am = importlib.util.module_from_spec(spec)
spec.loader.exec_module(am)


class Stub:
    def __init__(self, get=None, pages=None):
        self._get, self._pages, self.writes = get or {}, pages or {}, []

    def get(self, path):
        return self._get.get(path)

    def pages(self, path):
        return self._pages.get(path, [])

    def write(self, path, method, body):
        self.writes.append((path, method, body))


PR = {"number": 50, "title": "[WP-9] x", "base": {"ref": "main"},
      "merge_commit_sha": "abcdef0123456789", "merged": True}


class Closes(unittest.TestCase):
    def test_leading_lines_only(self):
        self.assertEqual(am.closing_lines("Closes #4\nCloses #5\nx\nCloses #6"), [4, 5])
        self.assertEqual(am.closing_lines("text\nCloses #4"), [])


class WpIssue(unittest.TestCase):
    def test_closes_open_issue(self):
        g = Stub({"issues/7": {"state": "open"}})
        st, _ = am.step_wp_issue(g, False, PR, [7])
        self.assertEqual(st, "done")
        self.assertEqual([w[0] for w in g.writes], ["issues/7/comments", "issues/7"])
        self.assertEqual(g.writes[1][2]["state_reason"], "completed")

    def test_closed_issue_stays(self):
        g = Stub({"issues/7": {"state": "closed"}})
        self.assertEqual(am.step_wp_issue(g, False, PR, [7])[0], "nothing")
        self.assertEqual(g.writes, [])

    def test_dry_run_writes_nothing(self):
        g = Stub({"issues/7": {"state": "open"}})
        self.assertEqual(am.step_wp_issue(g, True, PR, [7])[0], "done")
        self.assertEqual(g.writes, [])

    def test_no_closes_line(self):
        self.assertEqual(am.step_wp_issue(Stub(), False, PR, [])[0], "failed")


class Epic(unittest.TestCase):
    def parent(self, state="open", labels=("epic",)):
        return {"number": 3, "state": state, "labels": [{"name": l} for l in labels]}

    def test_last_sub_issue_closes_epic(self):
        g = Stub({"issues/7/parent": self.parent()},
                 {"issues/3/sub_issues": [{"number": 7, "state": "closed"}]})
        self.assertEqual(am.step_epic(g, False, [7])[0], "done")
        self.assertEqual(g.writes[1][0], "issues/3")

    def test_open_sub_issue_keeps_epic(self):
        g = Stub({"issues/7/parent": self.parent()},
                 {"issues/3/sub_issues": [{"number": 8, "state": "open"}]})
        self.assertEqual(am.step_epic(g, False, [7])[0], "nothing")
        self.assertEqual(g.writes, [])

    def test_no_parent_closed_parent_not_epic(self):
        self.assertEqual(am.step_epic(Stub(), False, [7])[0], "nothing")
        g = Stub({"issues/7/parent": self.parent("closed")})
        self.assertEqual(am.step_epic(g, False, [7])[0], "nothing")
        g = Stub({"issues/7/parent": self.parent(labels=())},
                 {"issues/3/sub_issues": []})
        self.assertEqual(am.step_epic(g, False, [7])[0], "nothing")

    def test_dry_run(self):
        g = Stub({"issues/7/parent": self.parent()}, {"issues/3/sub_issues": []})
        self.assertEqual(am.step_epic(g, True, [7])[0], "done")
        self.assertEqual(g.writes, [])


class Conflicts(unittest.TestCase):
    def test_lists_dirty_wp_prs(self):
        open_prs = [{"number": 50, "title": "[WP-9] x", "base": {"ref": "main"}},
                    {"number": 51, "title": "[WP-10] y", "base": {"ref": "main"}},
                    {"number": 52, "title": "[WP-11] z", "base": {"ref": "main"}},
                    {"number": 53, "title": "no id", "base": {"ref": "main"}}]
        g = Stub({"pulls/51": {"mergeable": False, "mergeable_state": "dirty"},
                  "pulls/52": {"mergeable": True, "mergeable_state": "clean"}},
                 {"pulls?state=open": open_prs})
        st, text = am.step_conflicts(g, 50)
        self.assertEqual(st, "done")
        self.assertIn("#51", text)
        self.assertNotIn("#52", text)

    def test_none(self):
        self.assertEqual(am.step_conflicts(Stub(), 50)[0], "nothing")


class Billing(unittest.TestCase):
    BODY = ("intro\n\n## Merged while CI was out of minutes\n\n- #1 (`aaa`): x\n- #2 (`bbb`): y\n\n"
            "## Found by the local gate\n\n- #587: z\n")

    def issues(self, body=None):
        return {"issues?state=open&labels=ci:billing":
                [{"number": 581, "body": self.BODY if body is None else body}]}

    def test_adds_line_at_end_of_list(self):
        g = Stub(pages=self.issues())
        local = {"jobs": {"test": "pass", "web": "not-run", "docker": "not-run"}}
        self.assertEqual(am.step_billing(g, False, PR, local)[0], "done")
        body = g.writes[0][2]["body"]
        lines = body.split("\n")
        i = lines.index("- #2 (`bbb`): y")
        self.assertTrue(lines[i + 1].startswith("- #50 (`abcdef0`, WP-9)"))
        self.assertIn("`docker`, `web`", lines[i + 1])
        self.assertEqual(lines[i + 2], "")
        self.assertIn("## Found by the local gate", body)

    def test_rerun_lists_once(self):
        g = Stub(pages=self.issues())
        am.step_billing(g, False, PR, None)
        body = g.writes[0][2]["body"]
        g2 = Stub(pages=self.issues(body))
        self.assertEqual(am.step_billing(g2, False, PR, None)[0], "nothing")
        self.assertEqual(g2.writes, [])

    def test_no_billing_issue(self):
        self.assertEqual(am.step_billing(Stub(), False, PR, None)[0], "nothing")

    def test_dry_run(self):
        g = Stub(pages=self.issues())
        self.assertEqual(am.step_billing(g, True, PR, None)[0], "done")
        self.assertEqual(g.writes, [])

    def test_heading_missing_is_added(self):
        self.assertIn(am.LIST_HEADING, am.add_to_list("intro\n", "- #1"))


class Housekeeping(unittest.TestCase):
    def runner(self, calls, rc=0):
        def run(*a):
            calls.append(a)
            return rc, "out"
        return run

    def test_runs_the_snapshot(self):
        calls = []
        st, _ = am.step_housekeeping(Stub(), False, PR, [7], self.runner(calls))
        self.assertEqual(st, "done")
        self.assertEqual(calls, [("scrum.py", "snapshot", "--fix-status")])

    def test_failure_reported(self):
        st, text = am.step_housekeeping(Stub(), False, PR, [7], self.runner([], rc=1))
        self.assertEqual(st, "failed")
        self.assertIn("failed", text)

    def test_dry_run_runs_nothing(self):
        calls = []
        am.step_housekeeping(Stub(), True, PR, [7], self.runner(calls))
        self.assertEqual(calls, [])


class Tokens(unittest.TestCase):
    def runner(self, calls, rc=0, text="{}"):
        def run(*a):
            calls.append(a)
            return rc, text
        return run

    def test_posts_the_report(self):
        calls = []
        st, text = am.step_tokens(Stub(), False, PR, [7], self.runner(calls))
        self.assertEqual(st, "done")
        self.assertIn("posted on #7", text)
        self.assertEqual(calls, [("token-report.py", "wp", "--issue", "7", "--pr", "50", "--post")])

    def test_once(self):
        g = Stub(pages={"issues/7/comments": [{"body": "<!-- tokens -->\nx"}]})
        calls = []
        st, _ = am.step_tokens(g, False, PR, [7], self.runner(calls))
        self.assertEqual((st, calls), ("nothing", []))

    def test_no_transcript_is_not_posted(self):
        st, text = am.step_tokens(Stub(), False, PR, [7],
                                  self.runner([], text="token-report: no transcript names #7"))
        self.assertEqual(st, "nothing")
        self.assertNotIn("posted", text)

    def test_failure_reported(self):
        st, text = am.step_tokens(Stub(), False, PR, [7], self.runner([], rc=1, text="a\nboom"))
        self.assertEqual(st, "failed")
        self.assertIn("boom", text)

    def test_dry_run_runs_nothing(self):
        calls = []
        st, _ = am.step_tokens(Stub(), True, PR, [7], self.runner(calls))
        self.assertEqual((st, calls), ("done", []))

    def test_no_issue(self):
        self.assertEqual(am.step_tokens(Stub(), False, PR, [], self.runner([]))[0], "nothing")


if __name__ == "__main__":
    unittest.main()
