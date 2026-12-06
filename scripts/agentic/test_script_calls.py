#!/usr/bin/env python3
"""Smoke tests: the scripts that import scripts/agentic/scrum.py still run against it.

Each test stubs the network calls of scrum.py with empty data and runs the
main function of one script. A removed helper or a changed signature in
scrum.py then fails here, not on the developer's machine. No network.

    python3 -B scripts/agentic/test_script_calls.py
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ghlib  # noqa: E402
import scrum  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextlib.contextmanager
def no_network():
    """Every scrum.py and ghlib.py fetch returns no data. patch.object fails when a
    helper is missing, so a removed helper fails the test."""
    with mock.patch.object(scrum, "fetch_issues", return_value=[]), \
            mock.patch.object(scrum, "fetch_links", return_value={}), \
            mock.patch.object(scrum, "fetch_open_prs", return_value=[]), \
            mock.patch.object(scrum, "fetch_merged_prs", return_value=[]), \
            mock.patch.object(ghlib, "pages", return_value=[]):
        yield


class ScriptCalls(unittest.TestCase):
    def test_orchestrate_next_runs(self):
        on = load("orchestrate_next", "orchestrate-next.py")
        out = io.StringIO()
        with no_network(), mock.patch.object(sys, "argv", ["orchestrate-next.py"]), \
                contextlib.redirect_stdout(out):
            on.main()
        self.assertIn("nothing to do", out.getvalue())

    def test_orchestrate_next_prints_the_freeze(self):
        on = load("orchestrate_next", "orchestrate-next.py")
        frozen = [{"number": 12, "title": "[Audit] wave-1 merge freeze", "body": "",
                   "state": "open", "labels": [{"name": "audit:freeze"}],
                   "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-01T00:00:00Z",
                   "comments": 0}]
        out = io.StringIO()
        with no_network(), mock.patch.object(scrum, "fetch_issues", return_value=frozen), \
                mock.patch.object(sys, "argv", ["orchestrate-next.py"]), \
                contextlib.redirect_stdout(out):
            on.main()
        self.assertTrue(out.getvalue().startswith("freeze"), out.getvalue())
        self.assertIn("#12", out.getvalue())

    def test_review_layers_runs(self):
        rl = load("review_layers", "review-layers.py")
        out = io.StringIO()
        with no_network(), contextlib.redirect_stdout(out):
            rl.main(["--since", "2026-11-01", "--json"])
        self.assertEqual(out.getvalue().strip(), "[]")

    def test_decisions_runs(self):
        dc = load("decisions", "decisions.py")
        out = io.StringIO()
        with no_network(), mock.patch.object(sys, "argv", ["decisions.py", "--since", "2026-11-01"]), \
                contextlib.redirect_stdout(out):
            dc.main()
        self.assertIn("no decisions", out.getvalue())

    def test_decisions_summary_runs(self):
        dc = load("decisions", "decisions.py")
        out = io.StringIO()
        with no_network(), mock.patch.object(sys, "argv", ["decisions.py", "--since", "2026-11-01",
                                                           "--summary"]), \
                contextlib.redirect_stdout(out):
            dc.main()
        self.assertEqual(out.getvalue().strip(), "Decisions: none recorded")

    def test_token_report_summary_runs(self):
        tr = load("token_report", "token-report.py")
        out = io.StringIO()
        with no_network(), mock.patch.object(sys, "argv", ["token-report.py", "summary",
                                                           "--since", "2026-11-01"]), \
                contextlib.redirect_stdout(out):
            tr.main()
        self.assertIn("Prices of", out.getvalue())

    def test_token_report_wp_runs(self):
        tr = load("token_report", "token-report.py")
        out = io.StringIO()
        argv = ["token-report.py", "--projects", tempfile.mkdtemp(), "wp", "--issue", "5",
                "--pr", "6", "--post"]
        with no_network(), mock.patch.object(ghlib, "api", return_value={"title": "[WP-1] x", "labels": []}), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            tr.main()
        self.assertIn("no transcript names #5", out.getvalue())


if __name__ == "__main__":
    unittest.main()
