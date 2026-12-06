#!/usr/bin/env python3
"""Tests for scripts/agentic/token-report.py. No network: fake transcripts.

    python3 -B scripts/agentic/test_token_report.py
"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("token_report", os.path.join(HERE, "token-report.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)


def usage(i=1, cw=10, cr=100, o=5):
    return {"input_tokens": i, "cache_creation_input_tokens": cw,
            "cache_read_input_tokens": cr, "output_tokens": o}


def assistant(mid, content, u, model="claude-sonnet-5-5", effort="medium"):
    return {"type": "assistant", "effort": effort,
            "message": {"id": mid, "model": model, "usage": u, "content": content}}


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(json.dumps(l) for l in lines) + "\n")


class Transcripts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        tool = {"type": "tool_use", "input": {"pullNumber": 702, "method": "get"}}
        write(os.path.join(self.dir, "s1.jsonl"), [
            user("/orchestrate"),
            # One response written on two lines (text block, then tool block).
            assistant("m1", [{"type": "text", "text": "Checking."}], usage()),
            assistant("m1", [tool], usage()),
            assistant("m2", [{"type": "text", "text": "Other work on #900."}], usage(cr=1000)),
        ])
        write(os.path.join(self.dir, "s1", "subagents", "agent-a.jsonl"), [
            user("WP-5, issue #629."), assistant("x1", [], usage(o=50), effort="low")])
        write(os.path.join(self.dir, "s1", "subagents", "agent-b.jsonl"), [
            user("Review PR #702."), assistant("y1", [], usage(o=7))])
        write(os.path.join(self.dir, "s1", "subagents", "agent-c.jsonl"), [
            user("Review PR #703."), assistant("z1", [], usage(o=9))])

    def test_dedupes_one_response(self):
        recs = tr.responses(os.path.join(self.dir, "s1.jsonl"))
        self.assertEqual(len(recs), 2)
        self.assertEqual(tr.total(recs), {"in": 2, "cache_write": 20, "cache_read": 1100, "out": 10,
                                          "cache_write_1h": 0, "n": 2})

    def test_response_in_two_sessions_counts_once(self):
        tool = {"type": "tool_use", "input": {"pullNumber": 702}}
        write(os.path.join(self.dir, "s2.jsonl"), [user("resume"), assistant("m1", [tool], usage())])
        rec = tr.wp_record(self.dir, 629, [702])
        self.assertEqual(rec["orchestrator"]["n"], 1)
        self.assertEqual(len(rec["session_ids"]), 2)

    def test_wp_record(self):
        rec = tr.wp_record(self.dir, 629, [702])
        self.assertEqual(rec["orchestrator"], {"in": 1, "cache_write": 10, "cache_read": 100,
                                               "out": 5, "cache_write_1h": 0, "n": 1})
        self.assertNotIn("orchestrator_unattributed", rec)
        self.assertEqual(rec["session_ids"], ["s1"])
        self.assertEqual(rec["orchestrator_model"], "claude-sonnet-5-5")
        self.assertEqual(rec["session_total"]["s1"]["cache_read"], 1100)
        self.assertEqual(rec["session_total"]["s1"]["n"], 2)
        roles = sorted((a["role"], a["out"], a["effort"]) for a in rec["agents"])
        self.assertEqual(roles, [("implementer", 50, "low"), ("reviewer", 7, "medium")])
        t = tr.wp_total({"orchestrator": rec["orchestrator"], "agents": rec["agents"]})
        self.assertEqual(t["out"], 62)


class TwoSessions(unittest.TestCase):
    def test_agent_counts_once(self):
        d = tempfile.mkdtemp()
        tool = {"type": "tool_use", "input": {"issue_number": 629}}
        for sid in ("s1", "s2"):
            write(os.path.join(d, sid + ".jsonl"), [
                user("/orchestrate"), assistant("m" + sid, [tool], usage(), model="claude-opus-4-7")])
            write(os.path.join(d, sid, "subagents", "agent-a.jsonl"), [
                user("WP-5, issue #629."), assistant("x1", [], usage(o=50))])
        rec = tr.wp_record(d, 629, [])
        self.assertEqual(rec["session_ids"], ["s1", "s2"])
        self.assertEqual(len(rec["agents"]), 1)
        self.assertEqual(rec["orchestrator"]["n"], 2)
        self.assertEqual(rec["session_total"]["s1"]["n"], 1)
        self.assertEqual(rec["session_total"]["s2"]["n"], 1)

    def test_one_hour_writes(self):
        d = tempfile.mkdtemp()
        u = usage(cw=100)
        u["cache_creation"] = {"ephemeral_1h_input_tokens": 60, "ephemeral_5m_input_tokens": 40}
        tool = {"type": "tool_use", "input": {"issue_number": 629}}
        write(os.path.join(d, "s1.jsonl"), [user("x"), assistant("m1", [tool], u),
                                            assistant("m2", [tool], usage(cw=10))])
        rec = tr.wp_record(d, 629, [])
        self.assertEqual(rec["orchestrator"]["cache_write_1h"], 60)
        self.assertEqual(rec["orchestrator"]["n"], 2)

    def test_none_found(self):
        rec = tr.wp_record(tempfile.mkdtemp(), 5, [])
        self.assertEqual((rec["session_ids"], rec["agents"]), ([], []))


class Money(unittest.TestCase):
    T = {"in": 0, "out": 0, "cache_read": 0, "cache_write": 1_000_000, "cache_write_1h": 400_000, "n": 1}

    def test_write_lifetimes(self):
        cost, note = tr.dollars(self.T, "claude-sonnet-5-5")
        self.assertAlmostEqual(cost, (600_000 * 1.25 + 400_000 * 2.0) * 3.0 / 1e6)
        self.assertEqual(note, "")

    def test_old_record_marked(self):
        old = {k: v for k, v in self.T.items() if k != "cache_write_1h"}
        cost, note = tr.dollars(old, "claude-haiku-4-5")
        self.assertAlmostEqual(cost, 1_000_000 * 1.25 * 1.0 / 1e6)
        self.assertEqual(note, "old")

    def test_both_marks_listed(self):
        old = {k: v for k, v in self.T.items() if k != "cache_write_1h"}
        self.assertEqual(tr.dollars(old, "mystery")[1], "?,old")

    def test_unknown_model(self):
        self.assertEqual(tr.dollars(self.T, None)[1], "?")

    def test_session_totals_old_and_new(self):
        z = {"in": 1, "cache_write": 2, "cache_read": 3, "out": 4}
        old = {"orchestrator": z, "orchestrator_unattributed": z, "issue": 7}
        self.assertEqual(tr.session_totals(old)["old-7"]["cache_read"], 6)
        self.assertEqual(tr.session_key(old), "old-7")
        new = {"orchestrator": z, "session_total": {"b": {**z, "n": 9}}, "session_ids": ["b", "a"],
               "issue": 8}
        self.assertEqual(tr.session_totals(new)["b"]["n"], 9)
        self.assertEqual(tr.session_key(new), "a")

    def test_shared_session_not_added(self):
        z = {"in": 1, "cache_write": 2, "cache_read": 3, "out": 4}
        r1 = {"orchestrator": z, "session_total": {"s": {**z, "n": 5, "out": 40}}, "issue": 1}
        r2 = {"orchestrator": z, "session_total": {"s": {**z, "n": 9, "out": 90},
                                                    "t": {**z, "n": 2}}, "issue": 2}
        m = tr.merge_sessions([r1, r2])
        self.assertEqual(m["s"]["out"], 90)
        self.assertEqual(m["s"]["n"], 9)
        self.assertEqual(m["t"]["n"], 2)

    def test_labels(self):
        issue = {"labels": [{"name": "wp"}, {"name": "model:sonnet"}, {"name": "needs-L2"}]}
        self.assertEqual(tr.issue_labels(issue), ["model:sonnet", "needs-L2"])
        self.assertEqual(tr.issue_labels({"labels": []}), [])


class SummaryOutput(unittest.TestCase):
    def test_session_prints_once_with_largest_n(self):
        import contextlib
        import io
        z = {"in": 1, "cache_write": 2, "cache_read": 3, "out": 4, "cache_write_1h": 0}

        def rec(issue, ids, st):
            return {"wp": f"WP-{issue}", "issue": issue, "rounds": 1, "session_ids": ids,
                    "session_total": st, "orchestrator": {**z, "n": 1}, "agents": []}
        recs = [rec(1, ["a", "b", "c"], {"a": {**z, "n": 5, "out": 50}, "b": {**z, "n": 2, "out": 20},
                                   "c": {**z, "n": 1, "out": 10}}),
                rec(2, ["b"], {"b": {**z, "n": 8, "out": 80}})]
        bodies = [tr.MARKER + "\n```json\n" + json.dumps(r) + "\n```" for r in recs]
        saved = tr.ghlib.pages
        self.addCleanup(setattr, tr.ghlib, "pages", saved)
        tr.ghlib.pages = lambda path: (
            [{"number": 1, "comments": 1}, {"number": 2, "comments": 1}]
            if "comments" not in path else [{"body": bodies[0 if "/1/" in path else 1]}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tr.cmd_summary(tr.argparse.Namespace(since="2026-11-01"))
        text = out.getvalue()
        self.assertEqual(text.count("session a:"), 1)
        self.assertEqual(text.count("session b:"), 1)
        self.assertIn("session a: n=5", text)
        self.assertIn("session b: n=8", text)
        self.assertIn("out=80", text)
        self.assertNotIn("out=20", text)
        # Each WP row sits after its session line and before the next one.
        a, b = text.index("session a:"), text.index("session b:")
        wp1, wp2 = text.index("WP-1 "), text.index("WP-2 ")
        self.assertTrue(a < wp1 < b < wp2)
        self.assertIn("other sessions", text)
        self.assertGreater(text.index("other sessions"), wp2)
        self.assertGreater(text.index("session c:"), text.index("other sessions"))


    def test_record_without_session(self):
        import contextlib
        import io
        z = {"in": 1, "cache_write": 2, "cache_read": 3, "out": 4, "cache_write_1h": 0}
        r = {"wp": "WP-7", "issue": 7, "rounds": 0, "session_ids": [], "session_total": {},
             "orchestrator": {**z, "n": 0}, "agents": []}
        body = tr.MARKER + "\n```json\n" + json.dumps(r) + "\n```"
        saved = tr.ghlib.pages
        self.addCleanup(setattr, tr.ghlib, "pages", saved)
        tr.ghlib.pages = lambda path: (
            [{"number": 7, "comments": 1}] if "comments" not in path else [{"body": body}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tr.cmd_summary(tr.argparse.Namespace(since="2026-11-01"))
        self.assertIn("old-7", out.getvalue())
        self.assertIn("WP-7", out.getvalue())


class NoTranscript(unittest.TestCase):
    def test_post_nothing(self):
        posts = []
        saved = tr.ghlib.api
        self.addCleanup(setattr, tr.ghlib, "api", saved)
        tr.ghlib.api = lambda path, method="GET", body=None, **k: (
            posts.append(path) if method == "POST" else {"title": "[WP-1] x", "labels": []})
        args = tr.argparse.Namespace(issue=5, pr=[6], post=True, projects=tempfile.mkdtemp())
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tr.cmd_wp(args)
        self.assertEqual(out.getvalue().strip(), "token-report: no transcript names #5")
        self.assertEqual(posts, [])


class Matching(unittest.TestCase):
    def test_names(self):
        self.assertTrue(tr.names('{"issue_number": 629}', 629, []))
        self.assertTrue(tr.names("repos/x/pulls/702/files", 1, [702]))
        self.assertTrue(tr.names("Merged WP-NN (#702).", 1, [702]))
        self.assertFalse(tr.names("#7020 and 702 apples", 1, [702]))

    def test_roles(self):
        self.assertEqual(tr.role_of("Review PR #5."), "reviewer")
        self.assertEqual(tr.role_of("WP-12, issue #40. Fix the latest bug."), "implementer")
        self.assertEqual(tr.role_of("L2 review PR #5."), "reviewer-l2")
        self.assertEqual(tr.role_of("WP-12, issue #40."), "implementer")
        self.assertEqual(tr.role_of("Tests of WP-4, issue #628."), "test-author")

    def test_role_labels_differ(self):
        labels = [tr.role_label(r) for r in
                  ("implementer", "reviewer", "reviewer-l2", "test-author", "other")]
        self.assertEqual(len(set(labels)), 5)


class Comment(unittest.TestCase):
    def test_round_trip(self):
        rec = {"wp": "WP-1", "issue": 1}
        body = f"{tr.MARKER}\n```json\n{json.dumps(rec)}\n```\n\n---\nfooter"
        self.assertEqual(tr.parse_comment(body), rec)
        self.assertIsNone(tr.parse_comment("no marker"))


def at(sec, d):
    d = dict(d)
    d["timestamp"] = "2026-11-14T%02d:%02d:%02d.000Z" % (10 + sec // 3600, sec // 60 % 60, sec % 60)
    return d


def tool_call(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def tool_result(tid, text):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def wu(cw, cr=0):
    return usage(cw=cw, cr=cr)


class Writes(unittest.TestCase):
    def run_writes(self, lines):
        path = os.path.join(tempfile.mkdtemp(), "t.jsonl")
        write(path, lines)
        return tr.analyze_writes(path)

    def test_start(self):
        r = self.run_writes([at(0, user("go")), at(1, assistant("a", [], wu(5000)))])
        self.assertEqual(r["sources"]["start"]["tokens"], 5000)
        self.assertEqual(list(r["sources"]), ["start"])

    def test_split_by_size(self):
        r = self.run_writes([
            at(0, user("go")),
            at(1, assistant("a", [tool_call("t1", "Read", {"p": "x"}),
                                  tool_call("t2", "mcp__github__get_file", {"p": "y"})],
                            wu(100, 1000))),
            at(2, tool_result("t1", "x" * 300)),
            at(3, tool_result("t2", "y" * 100)),
            at(4, assistant("b", [], wu(400, 1100))),
        ])
        s = r["sources"]
        # Items: the output of "a" (two inputs of 10 characters), Read 300, github 100.
        size = 2 * len('{"p": "x"}') + 300 + 100
        self.assertAlmostEqual(s["Read"]["tokens"], 400 * 300 / size)
        self.assertAlmostEqual(s["mcp__github__*"]["tokens"], 400 * 100 / size)
        self.assertGreater(s["Read"]["tokens"], 2 * s["mcp__github__*"]["tokens"])
        self.assertAlmostEqual(sum(v["tokens"] for k, v in s.items() if k != "start"), 400.0)
        top = r["writes"][0]
        self.assertEqual((top["source"], top["tokens"], top["input"]), ("Read", 400, '{"p": "x"}'))

    def test_cache_miss_after_wait(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(3601, assistant("b", [], wu(31000, 0), model="claude-opus-4-7")),
        ])
        self.assertEqual(r["sources"]["cache-miss"]["tokens"], 31000)
        m = r["misses"]
        self.assertEqual((m["count"], m["model_changes"]), (1, 1))
        self.assertEqual(m["waits"], [3600.0])

    def test_miss_that_keeps_a_shared_prefix(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 95765))),
            at(24000, assistant("b", [], wu(38333, 59815))),
        ])
        self.assertEqual(r["sources"]["cache-miss"]["tokens"], 38333)
        self.assertNotIn("assistant output", r["sources"])
        self.assertEqual(r["misses"]["count"], 1)

    def test_growing_context_is_no_miss(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [tool_call("t1", "Read", {"p": "x"})],
                                               wu(1000, 59765))),
            at(2, tool_result("t1", "x" * 300)),
            at(3, assistant("b", [], wu(500, 60765))),
        ])
        self.assertNotIn("cache-miss", r["sources"])
        self.assertEqual(r["misses"]["count"], 0)

    def test_queued_command_counts_as_user(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(2, {"type": "attachment", "attachment": {
                "type": "queued_command", "prompt": "n" * 300}}),
            at(3, assistant("b", [], wu(400, 31000))),
        ])
        self.assertAlmostEqual(r["sources"]["user"]["tokens"], 400.0)

    def test_wait_counts_from_the_last_response(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [tool_call("t1", "Bash", {"c": "x"})],
                                               wu(1000, 30000))),
            at(3000, tool_result("t1", "ok")),
            at(3600, user("back")),
            at(3601, assistant("b", [], wu(31000, 0))),
        ])
        self.assertEqual(r["misses"]["waits"], [3600.0])

    def test_synthetic_response_is_skipped(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(2, assistant("s", [], wu(0, 0), model="<synthetic>")),
            at(3, assistant("b", [], wu(31000, 0))),
        ])
        self.assertEqual(r["misses"]["count"], 1)
        self.assertEqual(r["misses"]["model_changes"], 0)
        self.assertEqual(r["sources"]["cache-miss"]["tokens"], 31000)

    def test_image_has_fixed_weight(self):
        img = [{"type": "image", "source": {"type": "base64", "data": "A" * 100000}}]
        self.assertEqual(tr.result_chars(img), tr.IMAGE_CHARS)

    def test_non_object_line_is_skipped(self):
        path = os.path.join(tempfile.mkdtemp(), "t.jsonl")
        write(path, [at(0, user("go")), at(1, assistant("a", [], wu(5000)))])
        with open(path, "a") as f:
            f.write("[1, 2]\n")
        self.assertEqual(tr.analyze_writes(path)["sources"]["start"]["tokens"], 5000)
        self.assertEqual(len(tr.responses(path)), 1)

    def test_source_order_and_path(self):
        r = self.run_writes([at(0, user("go")), at(1, assistant("a", [], wu(5000)))])
        r["sources"]["aaa"] = {"tokens": 9e9, "dollars": 0.0}
        r["sources"]["compaction"] = {"tokens": 1.0, "dollars": 0.0}
        names = [x["source"] for x in tr.writes_view(r)["sources"]]
        self.assertEqual(names, ["start", "compaction", "aaa"])
        self.assertEqual(r["writes"][0]["path"], "t.jsonl")

    def test_small_context_is_no_miss(self):
        r = self.run_writes([at(0, user("go")), at(1, assistant("a", [], wu(100, 0))),
                             at(2, assistant("b", [], wu(100, 0)))])
        self.assertNotIn("cache-miss", r["sources"])

    def test_read_within_slack_is_no_miss(self):
        r = self.run_writes([at(0, user("go")), at(1, assistant("a", [], wu(1000, 59000))),
                             at(2, assistant("b", [], wu(500, 59000)))])
        self.assertNotIn("cache-miss", r["sources"])
        self.assertEqual(r["misses"]["count"], 0)

    def test_context_below_floor_is_no_miss(self):
        r = self.run_writes([at(0, user("go")), at(1, assistant("a", [], wu(5000, 10000))),
                             at(2, assistant("b", [], wu(15000, 0)))])
        self.assertNotIn("cache-miss", r["sources"])
        self.assertEqual(r["misses"]["count"], 0)

    def test_zero_usage_response_after_compaction(self):
        zero = {"input_tokens": 0, "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0, "output_tokens": 0}
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(2, {"type": "system", "subtype": "compact_boundary"}),
            at(3, user("summary " * 100)),
            at(4, assistant("e", [], zero)),
            at(5, assistant("b", [], wu(6000, 0))),
        ])
        self.assertEqual(r["sources"]["compaction"]["tokens"], 6000)
        self.assertEqual(r["misses"]["count"], 0)

    def test_zero_usage_response_passes_its_content_on(self):
        zero = {"input_tokens": 0, "output_tokens": 0}
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(2, user("n" * 300)),
            at(3, assistant("e", [], zero)),
            at(4, assistant("b", [], wu(400, 31000))),
        ])
        self.assertAlmostEqual(r["sources"]["user"]["tokens"], 400.0)

    def test_compaction(self):
        r = self.run_writes([
            at(0, user("go")), at(1, assistant("a", [], wu(1000, 30000))),
            at(2, {"type": "system", "subtype": "compact_boundary"}),
            at(3, assistant("b", [], wu(6000, 0))),
        ])
        self.assertEqual(r["sources"]["compaction"]["tokens"], 6000)
        self.assertEqual(r["misses"]["count"], 0)

    def test_response_on_several_lines(self):
        r = self.run_writes([
            at(0, user("go")),
            at(1, assistant("a", [{"type": "text", "text": "hi"}], wu(500))),
            at(1, assistant("a", [tool_call("t1", "Bash", {"c": "ls"})], wu(500))),
            at(2, tool_result("t1", "z" * 50)),
            at(3, assistant("b", [], wu(60, 500))),
        ])
        self.assertEqual(r["sources"]["start"]["tokens"], 500)
        self.assertAlmostEqual(sum(v["tokens"] for v in r["sources"].values()), 560.0)
        self.assertIn("Bash", r["sources"])

    def test_totals(self):
        d = tempfile.mkdtemp()
        paths = []
        for n in ("a", "b"):
            paths.append(os.path.join(d, n + ".jsonl"))
            write(paths[-1], [at(0, user("go")), at(1, assistant("m", [], wu(100)))])
        v = tr.writes_view(tr.merge_writes([tr.analyze_writes(p) for p in paths]))
        self.assertEqual(v["total_tokens"], 200)
        self.assertEqual(v["sources"][0]["share"], 1.0)


class PriceSetting(unittest.TestCase):
    T = {"in": 1_000_000, "out": 1_000_000, "cache_read": 1_000_000, "cache_write": 0,
         "cache_write_1h": 0, "n": 1}
    CUSTOM = {"small": {"in": 1.0, "out": 2.0, "cache_read": 0.1},
              "large": {"in": 4.0, "out": 8.0, "cache_read": 0.4}}

    def test_empty_setting_uses_the_default_table(self):
        self.assertEqual(tr.price_table({}), (tr.DEFAULT_PRICES, tr.DEFAULT_PRICES_DATE))
        self.assertEqual(tr.price_table({"token_prices": {}})[0], tr.DEFAULT_PRICES)

    def test_setting_replaces_the_table(self):
        prices, date = tr.price_table({"token_prices": self.CUSTOM, "token_prices_date": "2027-01-02"})
        self.assertEqual((prices, date), (self.CUSTOM, "2027-01-02"))
        self.assertEqual(tr.price_table({"token_prices": self.CUSTOM})[1], "an unknown date")

    def test_bad_row_is_an_error(self):
        for bad in ({"x": {"in": 1.0, "out": 2.0}},
                    {"x": {"in": 1.0, "out": "2", "cache_read": 0.1}},
                    {"x": {"in": True, "out": 2.0, "cache_read": 0.1}},
                    {"x": 5}):
            with self.assertRaises(SystemExit):
                tr.price_table({"token_prices": bad})

    def test_dollars_with_a_custom_table(self):
        cost, note = tr.dollars(self.T, "vendor-small-2", self.CUSTOM)
        self.assertAlmostEqual(cost, 1.0 + 2.0 + 0.1)
        self.assertEqual(note, "")

    def test_unknown_model_gets_the_dearest_row(self):
        cost, note = tr.dollars(self.T, "vendor-mystery", self.CUSTOM)
        self.assertAlmostEqual(cost, 4.0 + 8.0 + 0.4)
        self.assertEqual(note, "?")
        # The default table: the dearest row is the one that the old script called opus.
        self.assertEqual(tr.price_row("mystery")[0], tr.DEFAULT_PRICES["opus"])

    def test_default_table_matches_the_documented_rows(self):
        self.assertEqual(sorted(tr.DEFAULT_PRICES), ["haiku", "opus", "sonnet"])


class Defaults(unittest.TestCase):
    def test_since_is_thirty_days_back(self):
        import datetime
        self.assertEqual(tr.default_since(datetime.date(2026, 12, 5)), "2026-11-05")

    def test_projects_folder_follows_transcript_digest(self):
        from unittest import mock
        home = os.path.realpath(tempfile.mkdtemp())
        cwd = os.path.realpath(tempfile.mkdtemp())
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(cwd)
        with mock.patch.dict(os.environ, {"HOME": home}):
            folder = tr.default_projects()
        slug = "".join(c if c.isalnum() else "-" for c in cwd)
        self.assertEqual(folder, os.path.join(home, ".claude", "projects", slug))


class ReviewLayersContract(unittest.TestCase):
    """review-layers.py loads this file and calls parse_comment and wp_dollars."""

    def test_review_layers_reads_the_cost(self):
        spec = importlib.util.spec_from_file_location("review_layers", os.path.join(HERE, "review-layers.py"))
        rl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rl)
        mod = rl.load_token_report()
        self.assertTrue(callable(mod.parse_comment) and callable(mod.wp_dollars))
        z = {"in": 1_000_000, "cache_write": 0, "cache_write_1h": 0, "cache_read": 0, "out": 0, "n": 1}
        rec = {"wp": "WP-1", "issue": 5, "orchestrator": z, "orchestrator_model": "claude-sonnet-5-5",
               "agents": []}
        body = tr.MARKER + "\n```json\n" + json.dumps(rec) + "\n```"
        saved = rl.ghlib.pages
        self.addCleanup(setattr, rl.ghlib, "pages", saved)
        rl.ghlib.pages = lambda path: [{"body": "other"}, {"body": body}]
        self.assertAlmostEqual(rl.wp_cost(mod, 5), 3.0)
        rl.ghlib.pages = lambda path: []
        self.assertIsNone(rl.wp_cost(mod, 5))


if __name__ == "__main__":
    unittest.main()
