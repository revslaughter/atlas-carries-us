#!/usr/bin/env python3
"""Tests for scripts/agentic/orchestrate-next.py. No network: they call the pure
functions.

    python3 -B scripts/agentic/test_orchestrate_next.py
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("orchestrate_next", os.path.join(HERE, "orchestrate-next.py"))
on = importlib.util.module_from_spec(spec)
spec.loader.exec_module(on)

PUSH = "2026-10-25T15:00:00Z"
T1 = "2026-10-25T15:10:00Z"
T2 = "2026-10-25T15:20:00Z"
T3 = "2026-10-25T15:30:00Z"
T4 = "2026-10-25T15:40:00Z"


def v(layer, verdict, at, text="x"):
    return {"body": f"<!-- review:{layer} verdict={verdict} -->\n{text}",
            "created_at": at, "html_url": "u"}


def wp(number, title="[WP-1] x", labels=(), priority=None, state="ready", pr=None):
    return {"number": number, "title": title, "state": "open", "kind": "wp",
            "labels": list(labels), "priority": priority, "icebox": False,
            "wp_state": state, "pr": pr}


PR = {"number": 10, "draft": False}


def acts(comments, labels=(), human_ok=True, pushed=PUSH):
    row = wp(1, labels=labels, state="in-review", pr=10)
    return on.pr_actions(PR, row, comments, pushed, human_ok)


def kinds(a):
    return [x["action"] for x in a]


class Start(unittest.TestCase):
    def test_order_limit_and_models(self):
        rows = [wp(5, labels=["model:opus"], priority="p1"),
                wp(3, priority="p0", labels=["model:haiku"]),
                wp(4), wp(2, state="blocked")]
        out = on.start_actions(rows, running=4, limit=6)
        self.assertEqual([a["ref"][:2] for a in out], ["#3", "#5"])
        self.assertEqual([a["model"] for a in out], ["haiku", "opus"])

    def test_none_when_full(self):
        self.assertEqual(on.start_actions([wp(1)], running=6, limit=6), [])

    def test_default_model_sonnet_and_test_author(self):
        out = on.start_actions([wp(1), wp(2, title="[Mod-4] Moderation tests", labels=["test-wp"])], 0, 6)
        self.assertEqual((out[0]["agent"], out[0]["model"]), ("implementer", "sonnet"))
        self.assertEqual((out[1]["agent"], out[1]["model"]), ("test-author", "opus"))

    def test_test_author_ignores_the_model_label(self):
        # The tests are the spec of an epic: a label cannot move them to haiku.
        out = on.start_actions([wp(2, labels=["test-wp", "model:haiku"])], 0, 6)
        self.assertEqual((out[0]["agent"], out[0]["model"]), ("test-author", "opus"))

    def test_test_author_keeps_the_effort_label(self):
        out = on.start_actions([wp(2, labels=["test-wp", "effort:high"])], 0, 6)
        self.assertEqual(out[0]["effort"], "high")


class IsTestWp(unittest.TestCase):
    def test_the_label_decides(self):
        self.assertTrue(on.is_test_wp(wp(1, title="[Mod-4] Moderation", labels=["test-wp"])))
        self.assertFalse(on.is_test_wp(wp(1, title="[Mod-4] Moderation")))

    def test_the_title_does_not_decide(self):
        # The title word "test" is no proof. These titles name tests, and each
        # WP belongs to an implementer.
        for t in ("[Mod-4] Moderation tests", "[WP-9] Add tests for the parser",
                  "[Process-1] Epic branches, test gate, protected paths, test-author agent",
                  "Write some tests"):
            self.assertFalse(on.is_test_wp(wp(1, title=t)), t)
            out = on.start_actions([wp(1, title=t)], 0, 6)
            self.assertEqual(out[0]["agent"], "implementer", t)

    def test_effort_from_label_and_default(self):
        out = on.start_actions([wp(1, priority="p0", labels=["effort:low"]), wp(2)], 0, 6)
        self.assertEqual([a["effort"] for a in out], ["low", "medium"])
        self.assertTrue(on.format_line(out[0]).rstrip().endswith("sonnet  low"))

    def test_fix_round_effort(self):
        a = acts([v("L1", "changes", T1)], labels=["effort:high"])
        self.assertEqual(a[0]["effort"], "high")
        self.assertEqual(acts([v("L1", "changes", T1)])[0]["effort"], "medium")


class Review(unittest.TestCase):
    def test_l1_missing_or_stale(self):
        self.assertEqual(kinds(acts([])), ["start-L1"])
        self.assertEqual(kinds(acts([v("L1", "approve", "2026-10-25T14:00:00Z")])), ["start-L1"])

    def test_l2_due(self):
        l2 = ["needs-L2"]
        self.assertEqual(kinds(acts([v("L1", "approve", T1)], labels=l2)), ["do-L2"])
        # An L2 from before the head push is stale.
        self.assertEqual(kinds(acts([v("L2", "approve", T1)], labels=l2, pushed=T2)), ["do-L2"])

    def test_one_reviewer_for_each_round(self):
        # Criterion 1 of WP-232: start-L1 without needs-L2, do-L2 with it,
        # never both for one round.
        self.assertEqual(kinds(acts([])), ["start-L1"])
        self.assertEqual(kinds(acts([], labels=["needs-L2"])), ["do-L2"])
        # L2 alone approves: no L1 runs.
        self.assertEqual(kinds(acts([v("L2", "approve", T1)], labels=["needs-L2"])),
                         ["merge-gate"])
        draft = dict(PR, draft=True)
        row = wp(1, labels=["needs-L2"], state="in-review", pr=10)
        a = on.pr_actions(draft, row, [v("L2", "approve", T1)], PUSH, True)
        self.assertEqual(kinds(a), ["mark-ready"])
        # After a fix push, the next round is L2 again, not L1.
        c = [v("L2", "changes", T1, "1. needs decision: no"), v("L2", "approve", T3)]
        self.assertEqual(kinds(acts(c[:1], labels=["needs-L2"], pushed=T2)), ["do-L2"])
        self.assertEqual(kinds(acts(c, labels=["needs-L2"], pushed=T2)), ["merge-gate"])

    def test_label_after_l1_starts_l2_on_the_same_head(self):
        # Criterion 1 of WP-232: needs-L2 arrives after L1 (an "L2
        # requested:" line, or the guard): do-L2 follows on the same head,
        # whatever L1 said.
        for verdict in ("approve", "changes"):
            a = acts([v("L1", verdict, T1, "L2 requested: a lock")], labels=["needs-L2"])
            self.assertEqual(kinds(a), ["do-L2"], verdict)
        c = [v("L1", "changes", T1), v("L2", "approve", T2)]
        self.assertEqual(kinds(acts(c, labels=["needs-L2"])), ["merge-gate"])

    def test_no_needs_l2_skips_l2(self):
        # Criterion 11 of WP-223: do-L2 only with needs-L2.
        self.assertEqual(kinds(acts([v("L1", "approve", T1)])), ["merge-gate"])
        draft = dict(PR, draft=True)
        row = wp(1, state="in-review", pr=10)
        a = on.pr_actions(draft, row, [v("L1", "approve", T1)], PUSH, True)
        self.assertEqual(kinds(a), ["mark-ready"])
        with_label = wp(1, labels=["needs-L2"], state="in-review", pr=10)
        a = on.pr_actions(draft, with_label, [v("L1", "approve", T1)], PUSH, True)
        self.assertEqual(kinds(a), ["do-L2"])

    def test_needs_l2_on_the_pr_counts(self):
        pr = dict(PR, labels=[{"name": "needs-L2"}])
        row = wp(1, state="in-review", pr=10)
        self.assertEqual(kinds(on.pr_actions(pr, row, [v("L1", "approve", T1)], PUSH, True)),
                         ["do-L2"])

    def test_stale_l2_changes_needs_a_new_l2(self):
        # After an L2 fix round, a new L2 follows the push, label or not.
        c = [v("L1", "approve", T1), v("L2", "changes", T2), v("L1", "approve", T4)]
        self.assertEqual(kinds(acts(c, pushed=T3)), ["do-L2"])

    def test_merge_gate(self):
        self.assertEqual(kinds(acts([v("L1", "approve", T1), v("L2", "approve", T2)])), ["merge-gate"])
        self.assertEqual(kinds(acts([v("L1", "approve", T1)])), ["merge-gate"])

    def test_needs_human(self):
        a = acts([v("L1", "approve", T1), v("L2", "approve", T2)], human_ok=False)
        self.assertEqual(kinds(a), ["needs-human"])
        self.assertEqual(a[0]["agent"], "developer")

    def test_fix_round_on_l1_and_l2(self):
        a = acts([v("L1", "changes", T1)])
        self.assertEqual((kinds(a), a[0]["agent"]), (["fix-round"], "implementer"))

    def test_l2_changes_escalates(self):
        a = acts([v("L1", "approve", T1), v("L2", "changes", T2)], labels=["needs-L2"])
        self.assertEqual(kinds(a), ["escalate"])
        self.assertIn("L2", a[0]["note"])
        yes = "1. needs decision: no\n2. needs decision: yes"
        a = acts([v("L1", "approve", T1), v("L2", "changes", T2, yes)], labels=["needs-L2"])
        self.assertEqual(kinds(a), ["escalate"])

    def test_l2_changes_without_decision_is_a_fix_round(self):
        no = "### For the developer\n1. needs decision: no. Fix as suggested."
        a = acts([v("L1", "approve", T1), v("L2", "changes", T2, no)], labels=["needs-L2"])
        self.assertEqual(kinds(a), ["fix-round"])
        self.assertIn("L2", a[0]["note"])
        # A second L2 changes escalates.
        c = [v("L1", "approve", T1), v("L2", "changes", T2, no),
             v("L1", "approve", T3), v("L2", "changes", T4, no)]
        self.assertEqual(kinds(acts(c, labels=["needs-L2"])), ["escalate"])

    def test_decision_marks_pick_fix_round_or_escalate(self):
        # Criterion 5 of WP-232, with L2 as the one reviewer.
        l2 = ["needs-L2"]
        no = "1. needs decision: no\n2. needs decision: no"
        a = acts([v("L2", "changes", T1, no)], labels=l2)
        self.assertEqual(kinds(a), ["fix-round"])
        self.assertIn("round 1", a[0]["note"])
        for body in ("1. needs decision: no\n2. needs decision: yes", "no mark"):
            a = acts([v("L2", "changes", T1, body)], labels=l2)
            self.assertEqual(kinds(a), ["escalate"], body)
            self.assertIn("decision", a[0]["note"])
        # A second changes after the fix round escalates, marks or not.
        c = [v("L2", "changes", T1, no), v("L2", "changes", T3, no)]
        a = acts(c, labels=l2, pushed=T2)
        self.assertEqual(kinds(a), ["escalate"])
        self.assertIn("second L2 changes", a[0]["note"])

    def test_escalate_at_three_rounds(self):
        c = [v("L1", "changes", T1), v("L1", "changes", T2),
             v("L1", "changes", T3), v("L1", "changes", T4)]
        self.assertEqual(kinds(acts(c)), ["escalate"])
        self.assertEqual(kinds(acts(c[:3])), ["fix-round"])

    def test_haiku_relabel_after_first_round(self):
        first = acts([v("L1", "changes", T1)], labels=["model:haiku"])
        self.assertEqual(kinds(first), ["fix-round"])
        self.assertEqual(first[0]["model"], "haiku")
        later = acts([v("L1", "changes", T1), v("L1", "changes", T2)], labels=["model:haiku"])
        self.assertEqual(kinds(later), ["relabel", "fix-round"])
        self.assertEqual(later[1]["model"], "sonnet")

    def test_escalated_and_unlinked_draft_skipped(self):
        self.assertEqual(acts([], labels=["status:escalated"]), [])
        out = on.plan([wp(1)], [{"number": 10, "draft": True}], {}, 0, 6)
        self.assertEqual(kinds(out), ["start-implementer"])
        # A draft with no WP row is not ours, even when it has comments.
        out = on.plan([wp(2)], [{"number": 10, "draft": True}], {10: ([], PUSH, True)}, 0, 6)
        self.assertEqual(kinds(out), ["start-implementer"])

    def test_wp_draft_is_reviewed_then_marked_ready(self):
        draft = dict(PR, draft=True)
        row = wp(1, state="in-review", pr=10)
        both = [v("L1", "approve", T1), v("L2", "approve", T2)]
        self.assertEqual(kinds(on.pr_actions(draft, row, [], PUSH, True)), ["start-L1"])
        row = wp(1, labels=["needs-L2"], state="in-review", pr=10)
        self.assertEqual(kinds(on.pr_actions(draft, row, [], PUSH, True)), ["do-L2"])
        self.assertEqual(kinds(on.pr_actions(draft, row, both, PUSH, True)), ["mark-ready"])
        # Marked ready before the human wait, so CI runs while the human reads.
        self.assertEqual(kinds(on.pr_actions(draft, row, both, PUSH, False)), ["mark-ready"])
        self.assertEqual(kinds(on.pr_actions(PR, row, both, PUSH, True)), ["merge-gate"])
        out = on.plan([row], [draft], {10: (both, PUSH, True)}, 0, 6)
        self.assertEqual(kinds(out), ["mark-ready"])

    def test_plan_combines_prs_and_starts(self):
        rows = [wp(1, state="in-review", pr=10), wp(2)]
        out = on.plan(rows, [PR], {10: ([], PUSH, True)}, 0, 6)
        self.assertEqual(kinds(out), ["start-L1", "start-implementer"])


FREEZE = {"number": 12, "title": "[Audit] wave-1 merge freeze", "url": ""}


class Freeze(unittest.TestCase):
    def test_a_freeze_line_comes_first(self):
        rows = [wp(1, state="in-review", pr=10)]
        out = on.plan(rows, [PR], {10: ([], PUSH, True)}, 0, 6, [FREEZE])
        self.assertEqual(kinds(out), ["freeze", "start-L1"])
        self.assertEqual(out[0]["ref"], "#12")
        self.assertEqual(out[0]["agent"], "orchestrator")
        self.assertIn("merge-gate", out[0]["note"])

    def test_no_wp_starts_while_frozen(self):
        out = on.plan([wp(1), wp(2)], [], {}, 0, 6, [FREEZE])
        self.assertEqual(kinds(out), ["freeze"])

    def test_review_and_fix_rounds_go_on_while_frozen(self):
        row = wp(1, state="in-review", pr=10)
        out = on.plan([row], [PR], {10: ([v("L1", "changes", T1)], PUSH, True)}, 0, 6, [FREEZE])
        self.assertEqual(kinds(out), ["freeze", "fix-round"])

    def test_two_freezes_two_lines(self):
        out = on.plan([], [], {}, 0, 6, [FREEZE, dict(FREEZE, number=13)])
        self.assertEqual([a["ref"] for a in out], ["#12", "#13"])

    def test_no_freeze_changes_nothing(self):
        out = on.plan([wp(1)], [], {}, 0, 6)
        self.assertEqual(kinds(out), ["start-implementer"])
        self.assertEqual(kinds(on.plan([wp(1)], [], {}, 0, 6, [])), ["start-implementer"])

    def test_the_line_prints(self):
        line = on.format_line(on.freeze_actions([FREEZE])[0])
        self.assertTrue(line.startswith("freeze"))
        self.assertIn("#12", line)


if __name__ == "__main__":
    unittest.main()
