#!/usr/bin/env python3
"""Tests for scripts/agentic/merge-gate.py. No network: they call the pure functions.

    python3 -B scripts/agentic/test_merge_gate.py
"""
import contextlib
import importlib.util
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("merge_gate", os.path.join(HERE, "merge-gate.py"))
mg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mg)

HEAD = "a" * 40
BASE = "b" * 40
PUSH = "2026-10-25T15:18:07Z"


def comment(body, at="2026-10-25T15:30:00Z", url="u"):
    return {"body": body, "created_at": at, "html_url": url}


def run(name, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion}


L1_OK = comment("<!-- review:L1 verdict=approve -->\nok")
L2_OK = comment("<!-- review:L2 verdict=approve -->\nok", at="2026-10-25T15:40:00Z")
PR = {"head": {"sha": HEAD}, "mergeable": True, "mergeable_state": "clean"}


def gates(**kw):
    args = dict(pr=PR, files=["src/x.py"], comments=[L1_OK, L2_OK],
                ci=("green", "ok"), labels={"needs-L2"}, approved=[], local=None,
                base_sha=BASE, pushed_at=PUSH)
    args.update(kw)
    return {g: (ok, why) for g, ok, why in mg.evaluate(**args)}


class Verdicts(unittest.TestCase):
    def test_latest_wins(self):
        old = comment("<!-- review:L1 verdict=approve -->", at="2026-10-25T15:20:00Z")
        new = comment("<!-- review:L1 verdict=changes -->", at="2026-10-25T15:25:00Z")
        latest, _ = mg.verdicts([new, old])
        self.assertEqual(latest["L1"]["verdict"], "changes")

    def test_escaped_marker_is_not_a_verdict(self):
        latest, escaped = mg.verdicts([comment("&lt;!-- review:L2 verdict=approve --&gt;", url="x")])
        self.assertNotIn("L2", latest)
        self.assertEqual(escaped, ["x"])

    def test_marker_must_lead(self):
        latest, _ = mg.verdicts([comment("text\n<!-- review:L1 verdict=approve -->")])
        self.assertEqual(latest, {})


class CIState(unittest.TestCase):
    def test_green_with_skips(self):
        self.assertEqual(mg.ci_state([run("changes"), run("docker", "skipped")], [])[0], "green")

    def test_all_skipped_is_not_green(self):
        # A draft PR: every job skipped.
        runs = [run("changes", "skipped"), run("test", "skipped"), run("web", "skipped")]
        self.assertEqual(mg.ci_state(runs, [])[0], "none")

    def test_red(self):
        state, why = mg.ci_state([run("changes"), run("test", "failure")], [])
        self.assertEqual(state, "red")
        self.assertIn("test (failure)", why)

    def test_pending(self):
        self.assertEqual(mg.ci_state([run("test", None, "in_progress")], [])[0], "pending")

    def test_out_of_minutes(self):
        runs = [run("changes", "failure"), run("test", "skipped")]
        text = ["The job was not started because recent account payments have failed "
                "or your spending limit needs to be increased."]
        self.assertEqual(mg.ci_state(runs, text)[0], "out-of-minutes")

    def test_billing_text_with_a_success_is_red(self):
        runs = [run("changes"), run("test", "failure")]
        self.assertEqual(mg.ci_state(runs, ["spending limit"])[0], "red")


class Gates(unittest.TestCase):
    def test_all_pass(self):
        self.assertTrue(all(ok for ok, _ in gates().values()))

    def test_marker_reads_contract_attribute(self):
        c = comment("<!-- review:L2 verdict=approve contract=additive -->\nok")
        latest, _ = mg.verdicts([c])
        self.assertEqual((latest["L2"]["verdict"], latest["L2"]["contract"]), ("approve", "additive"))
        latest, _ = mg.verdicts([L2_OK])
        self.assertIsNone(latest["L2"]["contract"])

    def test_contract_additive_needs_no_human(self):
        l2 = comment("<!-- review:L2 verdict=approve contract=additive -->", at="2026-10-25T15:40:00Z")
        g = gates(comments=[L1_OK, l2], labels={"contract"})
        self.assertTrue(g["4 human"][0])
        self.assertIn("additive", g["4 human"][1])

    def test_contract_breaking_or_unclassified_needs_human(self):
        for tag in (" contract=breaking", ""):
            l2 = comment(f"<!-- review:L2 verdict=approve{tag} -->", at="2026-10-25T15:40:00Z")
            g = gates(comments=[L1_OK, l2], labels={"contract"})
            self.assertFalse(g["4 human"][0], tag)
        self.assertFalse(gates(comments=[L1_OK], labels={"contract"})["4 human"][0])

    def test_contract_failure_names_the_reason(self):
        why = lambda comments: gates(comments=comments, labels={"contract"})["4 human"][1]
        changes = comment("<!-- review:L2 verdict=changes contract=additive -->", at="2026-10-25T15:40:00Z")
        self.assertIn("L2 verdict is changes", why([L1_OK, changes]))
        self.assertIn("no L2 verdict", why([L1_OK]))
        self.assertIn("not classified by L2", why([L1_OK, L2_OK]))

    def test_contract_breaking_passes_with_human(self):
        l2 = comment("<!-- review:L2 verdict=approve contract=breaking -->", at="2026-10-25T15:40:00Z")
        g = gates(comments=[L1_OK, l2], labels={"contract", "human-approved"})
        self.assertTrue(g["4 human"][0])

    def test_needs_human_beats_additive(self):
        l2 = comment("<!-- review:L2 verdict=approve contract=additive -->", at="2026-10-25T15:40:00Z")
        g = gates(comments=[L1_OK, l2], labels={"contract", "needs-human"})
        self.assertFalse(g["4 human"][0])

    def test_draft_fails(self):
        g = gates(pr=dict(PR, draft=True))
        self.assertFalse(g["0 draft"][0])
        self.assertNotIn("0 draft", gates())

    def test_skipped_ci_fails_for_code(self):
        self.assertFalse(gates(ci=("none", "no CI job ran"))["1 CI"][0])

    def test_red_ci_fails(self):
        self.assertFalse(gates(ci=("red", "failed: test"))["1 CI"][0])

    def test_docs_only_needs_no_ci(self):
        g = gates(files=["docs/a.md", "README.md"], ci=("none", ""))
        self.assertTrue(g["1 CI"][0])

    def test_code_is_not_docs_only(self):
        self.assertFalse(mg.is_docs_only(["docs/a.md", "src/x.py"]))

    def test_out_of_minutes_needs_local_run(self):
        oom = ("out-of-minutes", "")
        self.assertFalse(gates(ci=oom)["1 CI"][0])
        good = {"head": HEAD, "base": BASE, "ok": True, "jobs": {"test": "pass", "docker": "not-run"}}
        ok, why = gates(ci=oom, local=good)["1 CI"]
        self.assertTrue(ok)
        self.assertIn("not-run: docker", why)
        red = dict(good, jobs={"test": "pass", "web": "base-red"})
        self.assertIn("base-red: web", gates(ci=oom, local=red)["1 CI"][1])
        self.assertFalse(gates(ci=oom, local=dict(good, head="c" * 40))["1 CI"][0])
        self.assertFalse(gates(ci=oom, local=dict(good, base="c" * 40))["1 CI"][0])
        self.assertFalse(gates(ci=oom, local=dict(good, ok=False))["1 CI"][0])

    def test_stale_verdict_fails(self):
        g = gates(pushed_at="2026-10-25T15:35:00Z", labels=set())
        self.assertFalse(g["2 L1"][0])
        self.assertTrue(g["3 L2"][0])

    def test_l1_kept_across_deps_merge(self):
        g = gates(pushed_at="2026-10-25T15:35:00Z", l1_kept=True, labels=set())
        self.assertTrue(g["2 L1"][0])
        self.assertIn("deps files", g["2 L1"][1])

    def test_changes_verdict_fails(self):
        l2 = comment("<!-- review:L2 verdict=changes -->", at="2026-10-25T15:40:00Z")
        self.assertFalse(gates(comments=[L1_OK, l2])["3 L2"][0])

    def test_missing_verdict_fails(self):
        self.assertFalse(gates(comments=[L1_OK])["3 L2"][0])

    def test_l2_needs_the_label(self):
        # Criterion 12 of WP-223: without needs-L2, gate 3 needs no L2.
        g = gates(comments=[L1_OK], labels=set())
        self.assertEqual(g["3 L2"], (True, "no needs-L2"))
        self.assertFalse(gates(comments=[L1_OK], labels={"needs-L2"})["3 L2"][0])
        # A stale approve passes without the label, fails with it.
        late = "2026-10-25T15:45:00Z"
        self.assertTrue(gates(pushed_at=late, labels=set(), l1_kept=True)["3 L2"][0])
        self.assertFalse(gates(pushed_at=late, l1_kept=True)["3 L2"][0])

    def test_l2_changes_fails_with_or_without_the_label(self):
        l2 = comment("<!-- review:L2 verdict=changes -->", at="2026-10-25T15:40:00Z")
        for labels in (set(), {"needs-L2"}):
            ok, why = gates(comments=[L1_OK, l2], labels=labels)["3 L2"]
            self.assertFalse(ok, labels)
            self.assertIn("changes", why)
        # A changes verdict older than the head push still fails.
        ok, _ = gates(comments=[L1_OK, l2], labels=set(), pushed_at="2026-10-25T15:45:00Z")["3 L2"]
        self.assertFalse(ok)

    def test_one_reviewer_by_the_label(self):
        # Criterion 2 of WP-232: gate 2 asks for L1 only without needs-L2,
        # gate 3 asks for L2 only with it.
        g = gates(comments=[L2_OK])
        self.assertEqual(g["2 L1"], (True, "needs-L2: L2 reviews"))
        self.assertTrue(g["3 L2"][0])
        self.assertTrue(all(ok for ok, _ in g.values()))
        g = gates(comments=[L1_OK], labels=set())
        self.assertTrue(g["2 L1"][0])
        self.assertEqual(g["3 L2"], (True, "no needs-L2"))
        self.assertFalse(gates(comments=[L2_OK], labels=set())["2 L1"][0])
        self.assertFalse(gates(comments=[L1_OK])["3 L2"][0])

    def test_latest_changes_of_either_layer_fails(self):
        # Criterion 2 of WP-232.
        l1_no = comment("<!-- review:L1 verdict=changes -->", at="2026-10-25T15:30:00Z")
        l2_no = comment("<!-- review:L2 verdict=changes -->", at="2026-10-25T15:40:00Z")
        for labels in (set(), {"needs-L2"}):
            self.assertFalse(gates(comments=[l1_no], labels=labels)["2 L1"][0], labels)
            self.assertFalse(gates(comments=[L1_OK, l2_no], labels=labels)["3 L2"][0], labels)
        # An L1 changes, then an L2 approve on the same head (the label came
        # after L1): L2 triaged the L1 findings, so the gate passes.
        g = gates(comments=[l1_no, L2_OK])
        self.assertTrue(g["2 L1"][0])
        self.assertTrue(g["3 L2"][0])

    def test_needs_human(self):
        self.assertFalse(gates(labels={"needs-human"})["4 human"][0])
        self.assertTrue(gates(labels={"needs-human", "human-approved"})["4 human"][0])
        self.assertTrue(gates(labels={"needs-human"}, approved=["dev"])["4 human"][0])

    def test_conflict(self):
        self.assertFalse(gates(pr=dict(PR, mergeable=False, mergeable_state="dirty"))["5 conflict"][0])
        self.assertFalse(gates(pr=dict(PR, mergeable=None))["5 conflict"][0])

    def test_closed_pr_fails(self):
        self.assertFalse(gates(pr=dict(PR, state="closed"))["0 open"][0])

    def test_escaped_marker_fails(self):
        bad = comment("&lt;!-- review:L1 verdict=approve --&gt;", url="x")
        self.assertFalse(gates(comments=[L1_OK, L2_OK, bad])["markers"][0])


class Merge(unittest.TestCase):
    """merge(): the call that squash-merges. An epic branch never merges here."""

    def setUp(self):
        self.calls = []
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.saved = mg.ghlib.api
        mg.ghlib.api = lambda path, method="GET", body=None, **k: (
            self.calls.append((path, method, body)) or {"sha": "c" * 40})

    def tearDown(self):
        mg.ghlib.api = self.saved

    def pr(self, base, head):
        return {"number": 7, "title": "[A-1] x", "head": {"sha": HEAD, "ref": head},
                "base": {"ref": base}}

    def test_epic_into_main_is_refused_before_any_call(self):
        with self.assertRaises(SystemExit) as e:
            mg.merge(self.pr("main", "epic/auth"))
        self.assertIn("refused", str(e.exception))
        self.assertIn("8.6", str(e.exception))
        self.assertEqual(self.calls, [])

    def test_a_wp_into_an_epic_squash_merges_the_pinned_head(self):
        mg.merge(self.pr("epic/mod", "wp/mod-1-x"))
        path, method, body = self.calls[0]
        self.assertEqual((path, method), ("pulls/7/merge", "PUT"))
        self.assertEqual((body["merge_method"], body["sha"]), ("squash", HEAD))

    def test_a_wp_into_main_and_an_epic_into_an_epic_merge(self):
        mg.merge(self.pr("main", "wp/1-x"))
        mg.merge(self.pr("epic/b", "epic/a"))
        self.assertEqual(len(self.calls), 2)


FREEZE = {"number": 12, "title": "[Audit] wave-1 merge freeze",
          "url": "https://github.com/o/r/issues/12"}


class Freeze(unittest.TestCase):
    def test_no_freeze_passes(self):
        ok, why = gates()["6 freeze"]
        self.assertTrue(ok)
        self.assertIn("no audit merge freeze", why)

    def test_an_open_freeze_fails_and_names_the_issue(self):
        ok, why = gates(freezes=[FREEZE])["6 freeze"]
        self.assertFalse(ok)
        self.assertIn("#12", why)
        self.assertIn("[Audit] wave-1 merge freeze", why)
        self.assertIn("audit.py freeze close", why)

    def test_two_freezes_are_both_named(self):
        ok, why = mg.gate_freeze([FREEZE, dict(FREEZE, number=13)])
        self.assertFalse(ok)
        self.assertIn("#12, #13", why)

    def test_the_freeze_beats_every_other_pass(self):
        results = gates(freezes=[FREEZE])
        self.assertEqual([g for g, (ok, _) in results.items() if not ok], ["6 freeze"])

    def test_a_draft_or_a_docs_only_pr_is_frozen_too(self):
        self.assertFalse(gates(freezes=[FREEZE], files=["README.md"])["6 freeze"][0])
        self.assertFalse(gates(freezes=[FREEZE], pr=dict(PR, draft=True))["6 freeze"][0])


def fake_github(freeze_pages):
    """`pages` and `api` of ghlib for one open PR (#7) that passes every other gate."""
    pr = {"number": 7, "title": "[A-1] x", "body": "", "state": "open", "draft": False,
          "head": {"sha": HEAD, "ref": "wp/a-1-x"}, "base": {"ref": "main"},
          "mergeable": True, "mergeable_state": "clean", "labels": [{"name": "needs-L2"}]}
    commit = {"sha": HEAD, "commit": {"committer": {"date": PUSH}}}
    asked = []

    def pages(path):
        asked.append(path)
        if path.startswith("issues?state=open&labels="):
            return freeze_pages
        return {"pulls/7/files": [{"filename": "src/x.py"}],
                "issues/7/comments": [L1_OK, L2_OK], "pulls/7/reviews": [],
                "pulls/7/commits": [commit]}[path]

    def api(path, method="GET", body=None, missing_ok=False):
        if path.startswith("commits/") and path.endswith("check-runs?per_page=100"):
            return {"check_runs": [dict(run("test"), output={})]}
        if path.endswith("/check-suites"):
            return {"check_suites": [{"created_at": PUSH}]}
        if path == "branches/main":
            return {"commit": {"sha": BASE}}
        raise AssertionError(f"unexpected call: {path}")
    return pr, pages, api, asked


FREEZE_ISSUE = {"number": 12, "title": FREEZE["title"], "html_url": FREEZE["url"],
                "state": "open", "labels": [{"name": "audit:freeze"}]}


class FreezeEndToEnd(unittest.TestCase):
    """`collect` and `main` with GitHub stubbed: the freeze reaches the verdict."""

    def main_with(self, pages, api, pr):
        out = io.StringIO()
        with mock.patch.object(mg, "fetch_pr", return_value=pr), \
                mock.patch.object(mg.ghlib, "pages", pages), \
                mock.patch.object(mg.ghlib, "api", api), \
                mock.patch.object(mg, "merge") as merge, \
                mock.patch.object(sys, "argv", ["merge-gate.py", "7", "--merge"]), \
                contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as stop:
            mg.main()
        return stop.exception.code, merge, out.getvalue()

    def collect(self, freeze_pages):
        pr, pages, api, asked = fake_github(freeze_pages)
        with mock.patch.object(mg, "fetch_pr", return_value=pr), \
                mock.patch.object(mg.ghlib, "pages", pages), \
                mock.patch.object(mg.ghlib, "api", api):
            _, results = mg.collect(7, None)
        return {g: (ok, why) for g, ok, why in results}, asked

    def test_a_ready_pr_passes_with_no_freeze(self):
        results, asked = self.collect([])
        self.assertTrue(all(ok for ok, _ in results.values()), results)
        self.assertIn("issues?state=open&labels=audit%3Afreeze", asked)

    def test_the_open_freeze_issue_fails_the_gate(self):
        results, _ = self.collect([FREEZE_ISSUE])
        self.assertFalse(results["6 freeze"][0])
        self.assertEqual([g for g, (ok, _) in results.items() if not ok], ["6 freeze"])

    def test_merge_is_not_called_while_frozen(self):
        pr, pages, api, _ = fake_github([FREEZE_ISSUE])
        code, merge, out = self.main_with(pages, api, pr)
        self.assertEqual(code, 1)
        merge.assert_not_called()
        self.assertIn("FAIL  6 freeze", out)

    def test_merge_is_called_when_nothing_is_frozen(self):
        pr, pages, api, _ = fake_github([])
        code, merge, _ = self.main_with(pages, api, pr)
        self.assertEqual(code, 0)
        merge.assert_called_once()

    def test_a_failed_freeze_lookup_merges_nothing(self):
        pr, pages, api, _ = fake_github([])

        def broken(path):
            if path.startswith("issues?state=open&labels="):
                raise SystemExit("gh api failed")
            return pages(path)
        with mock.patch.object(mg, "fetch_pr", return_value=pr), \
                mock.patch.object(mg.ghlib, "pages", broken), \
                mock.patch.object(mg.ghlib, "api", api), \
                mock.patch.object(mg, "merge") as merge, \
                mock.patch.object(sys, "argv", ["merge-gate.py", "7", "--merge"]), \
                self.assertRaises(SystemExit) as stop:
            mg.main()
        self.assertNotEqual(stop.exception.code, 0)
        merge.assert_not_called()


class ClosedIssues(unittest.TestCase):
    def test_leading_lines_only(self):
        self.assertEqual(mg.ghlib.closing_lines("Closes #5\nCloses #6\n\nCloses #7"), [5, 6])
        self.assertEqual(mg.ghlib.closing_lines("## Summary\nCloses #5"), [])


if __name__ == "__main__":
    unittest.main()
