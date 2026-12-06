#!/usr/bin/env python3
"""Tests for scripts/agentic/review-layers.py. No network: stored fixtures.

    python3 -B scripts/agentic/test_review_layers.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("review_layers", os.path.join(HERE, "review-layers.py"))
rl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rl)


def c(body, at="2026-11-01T10:00:00Z"):
    return {"body": body, "created_at": at}


L1_CHANGES = c("<!-- review:L1 verdict=changes -->\n## Layer-1 review (independent)\n### Findings\n"
               "1. [blocking] a.go:4 — bad.\n2. [nit] b.go:1 — meh.\n3. [blocking] c.go:9 — worse.\n")
L1_OK = c("<!-- review:L1 verdict=approve -->\n### Findings\nNone.\n", at="2026-11-01T11:00:00Z")
L2_AGENT = c("<!-- review:L2 verdict=changes -->\n## Layer-2 review (independent)\n"
             "1. [blocking] d.go:2 — x.\n", at="2026-11-01T12:00:00Z")
L2_ORCH = c("<!-- review:L2 verdict=approve -->\n## Layer-2 review (orchestrator)\n"
            "1. [nit] e.go:3 — y.\n", at="2026-11-01T13:00:00Z")
ESC = c("&lt;!-- review:L1 verdict=approve --&gt;\n1. [nit] f.go:1 — z.\n", at="2026-11-01T14:00:00Z")


class Parse(unittest.TestCase):
    def test_marker_and_severities(self):
        p = rl.parse_comment(L1_CHANGES["body"])
        self.assertEqual((p["layer"], p["blocking"], p["nit"], p["source"]), ("L1", 2, 1, None))

    def test_not_a_review(self):
        self.assertIsNone(rl.parse_comment("hello\n<!-- review:L1 verdict=approve -->"))
        self.assertIsNone(rl.parse_comment(None))

    def test_escaped_marker(self):
        p = rl.parse_comment(ESC["body"])
        self.assertTrue(p["escaped"])
        self.assertEqual((p["layer"], p["nit"]), ("L1", 1))

    def test_l2_sources(self):
        self.assertEqual(rl.parse_comment(L2_AGENT["body"])["source"], "agent")
        self.assertEqual(rl.parse_comment(L2_ORCH["body"])["source"], "orchestrator")

    def test_contract_suffix(self):
        p = rl.parse_comment("<!-- review:L2 verdict=approve contract=additive -->\nx")
        self.assertEqual(p["layer"], "L2")


class Rows(unittest.TestCase):
    def test_rounds_per_layer_in_time_order(self):
        pr = {"number": 7, "title": "T"}
        rows = rl.rows_of(pr, [L2_ORCH, L1_OK, L1_CHANGES, L2_AGENT, c("plain")])
        self.assertEqual([(r["layer"], r["round"]) for r in rows],
                         [("L1", 1), ("L1", 2), ("L2", 1), ("L2", 2)])
        self.assertEqual(rows[0]["blocking"], 2)

    def test_verdict_and_time(self):
        rows = rl.rows_of({"number": 7}, [L1_OK, L1_CHANGES])
        self.assertEqual([(r["verdict"], r["at"]) for r in rows],
                         [("changes", "2026-11-01T10:00:00Z"), ("approve", "2026-11-01T11:00:00Z")])


class RunLine(unittest.TestCase):
    PR = {"number": 7, "title": "T"}

    def test_line_with_cost_and_escalation(self):
        rows = rl.rows_of(self.PR, [L1_CHANGES, L1_OK, L2_AGENT, L2_ORCH])
        line = rl.run_line(self.PR, rows, 1, 4.3149)
        self.assertEqual(line, "#7 T: L1+L2/agent+L2/orchestrator, 2 rounds, b=3 n=2, esc=1, $4.31")

    def test_line_without_record_or_review(self):
        self.assertEqual(rl.run_line({"number": 8, "title": "U"}, [], 0, None),
                         "#8 U: no review, 0 rounds, b=0 n=0, esc=0, $-")

    def test_table_one_line_for_each_pr(self):
        rows = rl.rows_of(self.PR, [L1_CHANGES])
        out = rl.table([self.PR, {"number": 8, "title": "U"}], rows, {7: 2}, {7: 1.5})
        self.assertEqual(out.splitlines(), ["#7 T: L1, 1 rounds, b=2 n=1, esc=2, $1.50",
                                            "#8 U: no review, 0 rounds, b=0 n=0, esc=0, $-"])

    def test_by_layer_breakdown(self):
        rows = rl.rows_of(self.PR, [L1_CHANGES, L1_OK, L2_ORCH])
        out = rl.table([self.PR], rows, by_layer=True).splitlines()
        self.assertEqual(out[1:], ["    L1 round 1: b=2 n=1 changes", "    L1 round 2: b=0 n=0 approve",
                                   "    L2/orchestrator round 1: b=0 n=1 approve"])
        self.assertEqual(len(rl.table([self.PR], rows).splitlines()), 1)

    def test_since_forms(self):
        self.assertEqual(rl.normalize_since("2026-11-16"), "2026-11-16T00:00:00Z")
        self.assertEqual(rl.normalize_since("2026-11-16T09:30"), "2026-11-16T09:30:00Z")
        self.assertEqual(rl.normalize_since("2026-11-16T09:30:15Z"), "2026-11-16T09:30:15Z")
        with self.assertRaises(SystemExit):
            rl.normalize_since("yesterday")


class Escalations(unittest.TestCase):
    def test_times_only_for_the_label(self):
        events = [{"event": "labeled", "label": {"name": "status:escalated"}, "created_at": "2026-11-01T12:30:00Z"},
                  {"event": "labeled", "label": {"name": "wp"}, "created_at": "2026-11-01T09:00:00Z"},
                  {"event": "unlabeled", "label": {"name": "status:escalated"}, "created_at": "2026-11-01T13:00:00Z"},
                  {"event": "closed", "created_at": "2026-11-01T14:00:00Z"}]
        self.assertEqual(rl.escalation_times(events), ["2026-11-01T12:30:00Z"])

    def test_reasons(self):
        pr = {"number": 7}
        rows = rl.rows_of(pr, [L1_CHANGES, L1_OK, L2_AGENT])
        self.assertEqual(rl.escalation_reason(rows), "L2 needs decision")
        again = rl.rows_of(pr, [L2_AGENT, c(L2_AGENT["body"], at="2026-11-01T15:00:00Z")])
        self.assertEqual(rl.escalation_reason(again), "second L2 changes")
        three = rl.rows_of(pr, [L1_CHANGES, c(L1_CHANGES["body"], at="2026-11-01T10:30:00Z"),
                                c(L1_CHANGES["body"], at="2026-11-01T10:40:00Z")])
        self.assertEqual(rl.escalation_reason(three), "3 fix rounds")
        self.assertEqual(rl.escalation_reason(rl.rows_of(pr, [L1_OK])), "other")

    def test_window_escalations_any_pr_state(self):
        ev = lambda n, name, at, kind="labeled": {"event": kind, "label": {"name": name}, "created_at": at,
                                                  "issue": {"number": n}}
        events = [ev(940, "status:escalated", "2026-11-28T10:00:00Z"),
                  ev(941, "status:escalated", "2026-11-10T10:00:00Z"),
                  ev(942, "wp", "2026-11-28T10:00:00Z"),
                  ev(943, "status:escalated", "2026-11-28T11:00:00Z", "unlabeled")]
        self.assertEqual(rl.window_escalations(events, "2026-11-20T00:00:00Z"),
                         [(940, "2026-11-28T10:00:00Z")])

    def test_rounds(self):
        pr = {"number": 7}
        self.assertEqual(rl.rounds_of([]), 0)
        self.assertEqual(rl.rounds_of(rl.rows_of(pr, [L1_OK, L2_ORCH])), 1)
        self.assertEqual(rl.rounds_of(rl.rows_of(pr, [L1_CHANGES, L1_OK])), 2)
        # A trailing `changes` (merged on a developer decision) adds no phantom round.
        self.assertEqual(rl.rounds_of(rl.rows_of(pr, [L1_OK, L2_AGENT])), 1)
        self.assertEqual(rl.rounds_of(rl.rows_of(pr, [L1_CHANGES])), 1)

    def test_recent_events_stop_at_the_first_old_page(self):
        pages = {1: [{"created_at": "2026-11-28T00:00:00Z"}] * 100,
                 2: [{"created_at": "2026-11-20T00:00:00Z"}] * 100,
                 3: [{"created_at": "2026-11-01T00:00:00Z"}] * 100}
        asked = []

        def fetch(n):
            asked.append(n)
            return pages[n]
        got = rl.recent_events(fetch, "2026-11-15T00:00:00Z")
        self.assertEqual(asked, [1, 2, 3])
        self.assertEqual(len(got), 300)
        asked.clear()
        rl.recent_events(fetch, "2026-11-25T00:00:00Z")
        self.assertEqual(asked, [1, 2])
        asked.clear()
        self.assertEqual(rl.recent_events(lambda n: asked.append(n) or [], "2026-11-25T00:00:00Z"), [])

    def test_choose_rows_picks_the_pr_that_covers_the_escalation(self):
        a = rl.rows_of({"number": 1}, [L1_CHANGES, L2_AGENT])        # 10:00, 12:00
        b = rl.rows_of({"number": 2}, [c(L1_OK["body"], at="2026-11-02T09:00:00Z")])
        self.assertEqual(rl.choose_rows([b, a], "2026-11-01T12:30:00Z"), a)
        self.assertEqual(rl.choose_rows([a, b], "2026-11-02T10:00:00Z"), b)
        self.assertEqual(rl.choose_rows([a, b], "2026-10-01T00:00:00Z"), [])
        self.assertEqual(rl.reasons_of(rl.choose_rows([b, a], "2026-11-01T12:30:00Z"), ["2026-11-01T12:30:00Z"]),
                         ["L2 needs decision"])

    def test_bad_token_comment_is_no_record(self):
        class TR:
            @staticmethod
            def parse_comment(body):
                raise ValueError("bad json")

            @staticmethod
            def wp_dollars(rec):
                return (1.0,)
        saved = rl.ghlib.pages
        rl.ghlib.pages = lambda path: [{"body": "<!-- tokens -->"}]
        try:
            self.assertIsNone(rl.wp_cost(TR, 5))
        finally:
            rl.ghlib.pages = saved

    def test_summary_excludes_json_and_sample(self):
        with self.assertRaises(SystemExit):
            rl.main(["--since", "2026-11-01", "--summary", "--json"])
        with self.assertRaises(SystemExit):
            rl.main(["--since", "2026-11-01", "--summary", "--sample", "3"])

    def test_reasons_use_rows_up_to_the_event(self):
        rows = rl.rows_of({"number": 7}, [L2_AGENT, c(L2_AGENT["body"], at="2026-11-01T15:00:00Z")])
        self.assertEqual(rl.reasons_of(rows, ["2026-11-01T12:30:00Z", "2026-11-01T16:00:00Z"]),
                         ["L2 needs decision", "second L2 changes"])

    def test_first_round_means_no_changes_verdict(self):
        pr = {"number": 7}
        self.assertTrue(rl.approved_first_round(rl.rows_of(pr, [L1_OK])))
        self.assertFalse(rl.approved_first_round(rl.rows_of(pr, [L1_OK, L2_AGENT])))
        self.assertIsNone(rl.approved_first_round([]))

    def test_summary(self):
        prs = [{"number": 7}, {"number": 8}, {"number": 9}]
        rows = rl.rows_of({"number": 7}, [L1_CHANGES, L1_OK]) + rl.rows_of({"number": 8}, [L1_OK])
        out = rl.summary(prs, rows, ["L2 needs decision", "other", "other"])
        self.assertEqual(out.splitlines(), ["PRs: 3", "Approved in the first round: 1/2 (50%)",
                                            "Escalations by reason: L2 needs decision 1, other 2"])
        self.assertIn("none", rl.summary([], [], []))
        self.assertIn("no reviewed PRs", rl.summary(prs, [], []))


class Sample(unittest.TestCase):
    def test_fixed_seed(self):
        prs = [{"number": n} for n in range(1, 31)]
        a = rl.sample(prs, 5, 3)
        self.assertEqual(a, rl.sample(prs, 5, 3))
        self.assertEqual(len(a), 5)
        self.assertEqual(rl.sample(prs, None, 3), prs)


if __name__ == "__main__":
    unittest.main()
