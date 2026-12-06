#!/usr/bin/env python3
"""Tests for scripts/agentic/review-eval.py. No network: the case file and temp comments.

    python3 -B scripts/agentic/test_review_eval.py
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("review_eval", os.path.join(HERE, "review-eval.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

DEFECT = {"id": "d1", "kind": "defect", "pr": 1, "sha": "a" * 40, "issue": 9, "file": "src/total.py",
          "defect": "x", "keywords": ["discount", "subtract"]}
CLEAN = {"id": "c1", "kind": "clean", "pr": 2, "sha": "b" * 40, "issue": 8, "file": None,
         "defect": "none known", "keywords": []}

HIT = """<!-- review:L1 verdict=changes -->
## Layer-1 review (independent)

### Findings
1. [nit] a.py:1 - meh.
2. [blocking] src/total.py:393 (`total`) - the Discount is added to the
   price. Fix it.
"""

MARK = "<!-- review:L1 verdict=changes -->\n"


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ev.main(argv)
    return out.getvalue()


def cases_file(cases, directory=None):
    path = os.path.join(directory or tempfile.mkdtemp(), "cases.json")
    with open(path, "w") as f:
        json.dump({"cases": cases}, f)
    return path


class Shipped(unittest.TestCase):
    def test_the_shipped_file_has_no_cases_and_a_valid_example(self):
        with open(ev.CASES) as f:
            data = json.load(f)
        self.assertEqual(data["cases"], [])
        self.assertIsNone(ev.check_case(data["example"]))
        self.assertEqual(ev.load_cases(), [])

    def test_the_example_works_as_a_case(self):
        with open(ev.CASES) as f:
            example = json.load(f)["example"]
        path = cases_file([example])
        self.assertEqual(ev.load_cases(path), [example])
        out = run(["prompts", "--reviewer", "pr-reviewer", "--cases", path])
        self.assertIn(f"=== {example['id']} (pr-reviewer) ===\nEval: review {example['sha']} "
                      f"against issue #{example['issue']}.", out)

    def test_no_cases_is_an_error_not_a_zero_score(self):
        for argv in (["prompts", "--reviewer", "pr-reviewer"], ["score", tempfile.mkdtemp()]):
            with self.assertRaises(SystemExit) as cm:
                run(argv)
            self.assertIn("no cases", str(cm.exception))
            self.assertIn("review-eval.md", str(cm.exception))

    def test_reviewer_agents_exist_and_have_eval_mode(self):
        for name in ("pr-reviewer", "pr-reviewer-l2"):
            path = os.path.join(ev.AGENTS, name + ".md")
            self.assertTrue(os.path.isfile(path), path)
            with open(path) as f:
                text = f.read()
            self.assertTrue("## Eval mode" in text, f"{name}: no Eval mode section")
            # The prompt that Eval mode shows is the prompt that the script prints.
            self.assertTrue(ev.prompt_of({"sha": "<sha>", "issue": "<n>"}) in text,
                            f"{name}: Eval mode shows another prompt")
            self.assertTrue("eval prompt" in text.split("## Input")[0] + text.split("## Input")[1][:400],
                            f"{name}: the Input section does not allow the eval prompt")


class Loading(unittest.TestCase):
    def bad(self, **change):
        case = dict(DEFECT, **change)
        path = cases_file([case])
        with self.assertRaises(SystemExit) as cm:
            ev.load_cases(path)
        return str(cm.exception)

    def test_bad_cases_are_errors(self):
        self.assertIn("kind", self.bad(kind="maybe"))
        self.assertIn("sha", self.bad(sha="abc123"))
        self.assertIn("sha", self.bad(sha="A" * 40))
        self.assertIn("`pr`", self.bad(pr="12"))
        self.assertIn("`issue`", self.bad(issue=None))
        self.assertIn("keywords", self.bad(keywords=[]))
        self.assertIn("keywords", self.bad(keywords=["a", "b", "c", "d"]))
        self.assertIn("keywords", self.bad(file=""))
        self.assertIn("`id`", self.bad(id="has space"))

    def test_a_repeated_id_is_an_error(self):
        with self.assertRaises(SystemExit) as cm:
            ev.load_cases(cases_file([DEFECT, DEFECT]))
        self.assertIn("duplicate", str(cm.exception))

    def test_a_missing_file_is_an_error(self):
        with self.assertRaises(SystemExit):
            ev.load_cases(os.path.join(tempfile.mkdtemp(), "nope.json"))

    def test_a_clean_case_needs_no_file_or_keywords(self):
        self.assertEqual(ev.load_cases(cases_file([CLEAN])), [CLEAN])


class Blocking(unittest.TestCase):
    def test_wrapped_finding_and_nit_skipped(self):
        f = ev.blocking_findings(HIT)
        self.assertEqual(len(f), 1)
        self.assertIn("Discount", f[0])
        self.assertIn("Fix it", f[0])

    def test_no_findings(self):
        self.assertEqual(ev.blocking_findings("### Findings\nNone.\n"), [])
        self.assertEqual(ev.blocking_findings(None), [])

    def test_stops_at_heading(self):
        text = "1. [blocking] a.py:1 - bad.\n### Acceptance criteria\nAll met.\n"
        self.assertEqual(ev.blocking_findings(text), ["1. [blocking] a.py:1 - bad."])

    def test_dash_and_star_bullets(self):
        text = "- [blocking] a.py:1 - one.\n* [BLOCKING] b.py:2 - two.\n"
        self.assertEqual(len(ev.blocking_findings(text)), 2)


class Score(unittest.TestCase):
    def test_hit_needs_file_and_keyword(self):
        self.assertEqual(ev.score_case(DEFECT, HIT)["result"], "hit")
        no_kw = "1. [blocking] src/total.py:3 - other thing.\n"
        no_file = "1. [blocking] src/other.py:3 - a discount entry.\n"
        nit_only = "1. [nit] src/total.py:3 - discount.\n"
        for text in (no_kw, no_file, nit_only, None):
            self.assertEqual(ev.score_case(DEFECT, text)["result"], "miss")

    def test_base_name_is_not_enough(self):
        text = "1. [blocking] total.py:3 - discount is wrong.\n"
        self.assertEqual(ev.score_case(DEFECT, text)["result"], "miss")
        other_dir = "1. [blocking] other/src/total.py:3 - discount is wrong.\n"
        self.assertEqual(ev.score_case(DEFECT, other_dir)["result"], "miss")
        self.assertEqual(ev.score_case(DEFECT, "1. [blocking] src/total.py - discount.\n")["result"], "hit")

    def test_same_base_name_other_file_is_a_miss(self):
        case = dict(DEFECT, file="a/README.md", keywords=["conflicts"])
        text = "1. [blocking] b/README.md:70 - this conflicts with x.\n"
        self.assertEqual(ev.score_case(case, text)["result"], "miss")
        text = "1. [blocking] a/README.md:70 - this conflicts with x.\n"
        self.assertEqual(ev.score_case(case, text)["result"], "hit")

    def test_keyword_is_a_whole_word(self):
        case = dict(DEFECT, keywords=["wait"])
        self.assertEqual(ev.score_case(case, "1. [blocking] src/total.py:3 - awaiting it.\n")["result"], "miss")
        self.assertEqual(ev.score_case(case, "1. [blocking] src/total.py:3 - the wait is long.\n")["result"], "hit")

    def test_wrapped_issue_reference_stays_in_the_finding(self):
        text = "1. [blocking] a.py:1 - bad, see\n   #957: the cause.\n"
        self.assertEqual(ev.blocking_findings(text), ["1. [blocking] a.py:1 - bad, see #957: the cause."])

    def test_false_block_on_clean(self):
        r = ev.score_case(CLEAN, MARK + "1. [blocking] a.py:1 - x.\n2. [blocking] b.py:2 - y.\n")
        self.assertEqual((r["result"], r["blocking"]), ("false block", 2))
        self.assertEqual(ev.score_case(CLEAN, MARK + "1. [nit] a.py:1 - x.\n")["result"], "ok")
        self.assertEqual(ev.score_case(CLEAN, MARK + "Findings: None.\n")["result"], "ok")

    def test_clean_without_review_is_no_review(self):
        self.assertEqual(ev.score_case(CLEAN, None)["result"], "no review")
        self.assertEqual(ev.score_case(CLEAN, "Findings: None.\n")["result"], "no review")
        self.assertEqual(ev.score_case(CLEAN, "&lt;!-- review:L1 verdict=approve --&gt;\nNone.\n")["result"], "ok")
        t = ev.totals([ev.score_case(CLEAN, None), ev.score_case(CLEAN, MARK + "None.\n")])
        self.assertEqual((t["clean_cases"], t["clean_no_review"]), (1, 1))

    def test_score_command_and_totals(self):
        with tempfile.TemporaryDirectory() as d:
            cases = cases_file([DEFECT, CLEAN, dict(DEFECT, id="d2")])
            with open(os.path.join(d, "d1.md"), "w") as f:
                f.write(HIT)
            with open(os.path.join(d, "c1.md"), "w") as f:
                f.write(MARK + "1. [blocking] z.py:1 - false alarm.\n")
            out = run(["score", d, "--cases", cases])
            self.assertRegex(out, r"d1\s+hit")
            self.assertRegex(out, r"d2\s+miss.*\(no comment\)")
            self.assertRegex(out, r"c1\s+false block")
            self.assertIn("defects: 1/2 hit", out)
            self.assertIn("clean:   1/1 cases with a false block (1 false blocking findings)", out)
            data = json.loads(run(["score", d, "--cases", cases, "--json"]))
            self.assertEqual(data["totals"]["hits"], 1)
            self.assertEqual(data["totals"]["missing_comments"], 1)

    def test_txt_comment_files_count(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "d1.txt"), "w") as f:
                f.write(HIT)
            self.assertIn("defects: 1/1 hit", run(["score", d, "--cases", cases_file([DEFECT])]))

    def test_score_needs_a_folder(self):
        with self.assertRaises(SystemExit):
            run(["score", os.path.join(tempfile.mkdtemp(), "nope"), "--cases", cases_file([DEFECT])])


class Prompts(unittest.TestCase):
    def test_one_prompt_for_each_case(self):
        path = cases_file([DEFECT, CLEAN])
        out = run(["prompts", "--reviewer", "pr-reviewer-l2", "--cases", path])
        self.assertEqual(out.count("=== "), 2)
        self.assertIn(f"=== d1 (pr-reviewer-l2) ===\nEval: review {'a' * 40} against issue #9.", out)
        data = json.loads(run(["prompts", "--reviewer", "pr-reviewer", "--cases", path, "--json"]))
        self.assertEqual([d["id"] for d in data], ["d1", "c1"])
        self.assertEqual(data[1]["prompt"], f"Eval: review {'b' * 40} against issue #8.")

    def test_unknown_reviewer(self):
        for bad in ("nobody", "../x", "pr-reviewer.md", ""):
            with self.assertRaises(SystemExit):
                run(["prompts", "--reviewer", bad, "--cases", cases_file([DEFECT])])


if __name__ == "__main__":
    unittest.main()
