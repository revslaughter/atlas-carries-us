#!/usr/bin/env python3
"""Tests for audit.py. No network.

    python3 -B scripts/agentic/test_audit.py
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import scrum  # noqa: E402

spec = importlib.util.spec_from_file_location("audit", os.path.join(HERE, "audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def run(argv):
    """main(argv) with its output. Returns (exit text or code, output)."""
    out, code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(out):
            code = audit.main(argv)
    except SystemExit as e:
        code = e.code
    return code, out.getvalue()


def block(id, loc, claim, repro="make test", sev="high", extra=""):
    lens = id.split("-")[1]
    return (f"````finding\nid: {id}\nlens: {lens}\nseverity: {sev}\nlocation: {loc}\n"
            f"claim: {claim}\nreproduction: |\n  {repro}\n{extra}````\n")


A = block("F-3-1", "src/handler/post.py:40", "page size is not capped on the list route", "short")
B = block("F-2-1", "src/handler/post.py:42", "list route does not cap the page size",
          "line one\n  line two with more detail")
C = block("F-4-1", "src/store/tx.py:10", "lost update under commit")


class Parse(unittest.TestCase):
    def test_parse_blocks_and_multiline(self):
        fs = audit.parse_reports("intro\n" + A + "text\n" + B)
        self.assertEqual([f["id"] for f in fs], ["F-3-1", "F-2-1"])
        self.assertIn("line two", fs[1]["reproduction"])
        self.assertEqual(fs[0]["reproduction"], "short")

    def test_missing_key(self):
        text = "````finding\nid: F-1-1\nlens: 1\nseverity: low\nlocation: a:1\nclaim: x\n````\n"
        with self.assertRaisesRegex(ValueError, "missing reproduction"):
            audit.parse_reports(text)

    def test_bad_severity_and_unclosed(self):
        with self.assertRaises(ValueError):
            audit.parse_reports(block("F-1-1", "a.py:1", "x", sev="huge"))
        with self.assertRaisesRegex(ValueError, "not closed"):
            audit.parse_reports("````finding\nid: F-1-1\n")

    def test_bad_id(self):
        with self.assertRaisesRegex(ValueError, "not F-<lens>-<n>"):
            audit.parse_reports(block("X-1-1", "a.py:1", "x"))

    def test_code_fence_inside_reproduction(self):
        text = block("F-1-1", "a.py:1", "x", "```sh\n  code\n  ```")
        self.assertIn("```sh", audit.parse_reports(text)[0]["reproduction"])

    def test_a_sweep_finding(self):
        text = block("F-sweep-1", "a.py:1", "x").replace("lens: sweep", "lens: sweep")
        f = audit.parse_reports(text)[0]
        self.assertEqual((f["id"], f["lens"]), ("F-sweep-1", "sweep"))
        self.assertIn("audit:lens-sweep", audit.labels(f))


class Where(unittest.TestCase):
    def loc(self, text):
        return audit.where({"location": text})

    def test_path_and_line(self):
        self.assertEqual(self.loc("src/a.py:40"), ("src/a.py", 40))
        self.assertEqual(self.loc("src/a.py"), ("src/a.py", None))

    def test_hyphens_stay_in_the_path(self):
        # The source script cut a path at its first hyphen.
        self.assertEqual(self.loc("src/my-file.py:3"), ("src/my-file.py", 3))
        self.assertEqual(self.loc("scripts/install-deps.sh"), ("scripts/install-deps.sh", None))

    def test_range_and_more_places(self):
        self.assertEqual(self.loc("src/a.py:40-50"), ("src/a.py", 40))
        self.assertEqual(self.loc("src/a.py:40, src/b.py:9"), ("src/a.py", 40))
        self.assertEqual(self.loc("src/a.py:40 (and 41)"), ("src/a.py", 40))
        self.assertEqual(self.loc("src/a.py:7\nsrc/b.py:9"), ("src/a.py", 7))

    def test_brackets_and_drive_letters(self):
        self.assertEqual(self.loc("routes/[id]/+page.ts:7"), ("routes/[id]/+page.ts", 7))
        self.assertEqual(self.loc("C:/x/a.py:3"), ("C:/x/a.py", 3))


class Dedupe(unittest.TestCase):
    def test_merges_same_location_and_claim(self):
        kept, pairs = audit.dedupe(audit.parse_reports(A + B + C))
        self.assertEqual([k["id"] for k in kept], ["F-2-1", "F-4-1"])
        self.assertEqual(pairs, [("F-2-1", "F-3-1")])
        self.assertEqual(kept[0]["also"], "F-3-1")

    def test_far_lines_or_other_claim_stay_apart(self):
        far = block("F-2-2", "src/handler/post.py:400", "list route does not cap the page size")
        self.assertEqual(len(audit.dedupe(audit.parse_reports(A + far))[0]), 2)
        other = block("F-2-2", "src/handler/post.py:41", "token leaks in error text")
        self.assertEqual(len(audit.dedupe(audit.parse_reports(A + other))[0]), 2)

    def test_two_files_with_hyphens_stay_apart(self):
        # One claim, two files whose names share a first word.
        a = block("F-1-1", "src/cache-user.py:10", "cache key ignores the user")
        b = block("F-2-1", "src/cache-order.py:11", "cache key ignores the user")
        self.assertEqual(len(audit.dedupe(audit.parse_reports(a + b))[0]), 2)
        c = block("F-2-2", "src/cache-user.py", "cache key ignores the user")
        self.assertEqual(len(audit.dedupe(audit.parse_reports(a + c))[0]), 1)

    def test_a_later_winner_keeps_the_ids_merged_before(self):
        # The source script lost F-1-1 here: the new winner had no `also` of its own.
        fs = audit.parse_reports(
            block("F-1-1", "a.py:1", "cache key ignores user", "x") +
            block("F-2-1", "a.py:2", "cache key ignores user", "xx") +
            block("F-3-1", "a.py:3", "cache key ignores user", "xxx"))
        kept, _ = audit.dedupe(fs)
        self.assertEqual(kept[0]["also"], "F-1-1, F-2-1")

    def test_a_json_rerun_keeps_and_does_not_repeat_ids(self):
        fs = audit.parse_reports(block("F-1-1", "a.py:1", "cache key ignores user", "x") +
                                 block("F-2-1", "a.py:2", "cache key ignores user", "xx"))
        once, _ = audit.dedupe(fs)
        again, pairs = audit.dedupe(once + audit.parse_reports(
            block("F-3-1", "a.py:3", "cache key ignores user", "x")))
        self.assertEqual(again[0]["also"], "F-1-1, F-3-1")
        self.assertEqual(pairs, [("F-2-1", "F-3-1")])

    def test_an_id_that_both_sides_hold_appears_once(self):
        a, b = audit.parse_reports(block("F-1-1", "a.py:1", "cache key ignores user", "x") +
                                   block("F-2-1", "a.py:2", "cache key ignores user", "xx"))
        kept, _ = audit.dedupe([dict(a, also="F-9-9, F-8-8"), dict(b, also="F-9-9")])
        ids = kept[0]["also"].split(", ")
        self.assertEqual(sorted(ids), ["F-1-1", "F-8-8", "F-9-9"])

    def test_the_better_reproduction_wins_then_the_higher_severity(self):
        low = block("F-1-1", "a.py:1", "cache key ignores user", "same", sev="low")
        high = block("F-2-1", "a.py:1", "cache key ignores user", "same", sev="critical")
        kept, pairs = audit.dedupe(audit.parse_reports(low + high))
        self.assertEqual((kept[0]["id"], pairs), ("F-2-1", [("F-2-1", "F-1-1")]))

    def test_three_reports_of_one_defect(self):
        fs = audit.parse_reports(
            block("F-1-1", "a.py:1", "cache key ignores user", "x") +
            block("F-2-1", "a.py:2", "cache key ignores user", "xx") +
            block("F-3-1", "a.py:3", "cache key ignores user", "xxx"))
        kept, pairs = audit.dedupe(fs)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["id"], "F-3-1")
        self.assertEqual(set(kept[0]["also"].split(", ")), {"F-1-1", "F-2-1"})


class File(unittest.TestCase):
    def test_title_labels_body(self):
        f = audit.parse_reports(block("F-3-1", "a.py:1", "bad", extra="verdict: confirmed\n"))[0]
        self.assertEqual(audit.issue_title(f), "[Audit] F-3-1: bad")
        self.assertEqual(audit.labels(f), ["audit", "audit:lens-3", "sev:high", "audit:confirmed"])
        self.assertIn("make test", audit.issue_body(f))

    def test_files_once(self):
        fs = audit.parse_reports(A + C)
        made = []

        def create(title, body, lbls):
            made.append(title)

        with contextlib.redirect_stdout(io.StringIO()):
            audit.file_findings(fs, [], create, False)
            self.assertEqual(len(made), 2)
            again, skipped = audit.file_findings(fs, made, create, False)
        self.assertEqual((again, len(made)), ([], 2))
        self.assertEqual(skipped, ["F-3-1", "F-4-1"])

    def test_dry_run_creates_nothing(self):
        made = []
        with contextlib.redirect_stdout(io.StringIO()):
            filed, _ = audit.file_findings(audit.parse_reports(A), [], lambda *a: made.append(a), True)
        self.assertEqual((len(filed), made), (1, []))

    def test_one_id_twice_in_a_run_files_once(self):
        made = []
        with contextlib.redirect_stdout(io.StringIO()):
            filed, skipped = audit.file_findings(audit.parse_reports(A + A), [], lambda *a: made.append(a), False)
        self.assertEqual((len(made), skipped), (1, ["F-3-1"]))


def lens_text(rows=None, briefs=None):
    rows = rows if rows is not None else [
        "| 1 | Security | Act as someone else | `src/auth/`, `src/api/` | opus |",
        "| 2 | Tests | Pass when wrong | `tests/` | sonnet |"]
    briefs = briefs if briefs is not None else {
        1: "1. First question\n   that continues here.\n2. Second question",
        2: "1. Remove a guard"}
    text = ("# Audit lenses\n\n## 1. The table\n\n"
            "| # | Lens | Attacker goal | Main files | Auditor model |\n"
            "| - | ---- | ------------- | ---------- | ------------- |\n")
    text += "\n".join(rows) + "\n\n## 2. The briefs\n\n"
    for n, body in briefs.items():
        text += f"### Lens {n} \u2014 Name {n}\n\n{body}\n\n"
    return text


class Lenses(unittest.TestCase):
    def test_a_good_file(self):
        lenses = audit.parse_lenses(lens_text())
        self.assertEqual([l["n"] for l in lenses], [1, 2])
        one = lenses[0]
        self.assertEqual((one["name"], one["model"], one["verifier"]), ("Security", "opus", "sonnet"))
        self.assertEqual(one["files"], ["src/auth/", "src/api/"])
        self.assertEqual(one["questions"], ["First question that continues here.", "Second question"])
        self.assertEqual(lenses[1]["verifier"], "opus")

    def test_the_verifier_runs_on_the_other_model(self):
        for auditor, verifier in (("opus", "sonnet"), ("sonnet", "opus")):
            self.assertEqual(audit.VERIFIER[auditor], verifier)
        self.assertEqual(set(audit.VERIFIER), set(audit.MODELS))

    def test_rows_may_come_in_any_order(self):
        rows = ["| 2 | Tests | g | `t/` | sonnet |", "| 1 | Sec | g | `s/` | opus |"]
        self.assertEqual([l["n"] for l in audit.parse_lenses(lens_text(rows))], [1, 2])

    def assertFault(self, text, fragment):
        with self.assertRaises(ValueError) as e:
            audit.parse_lenses(text)
        self.assertIn(fragment, str(e.exception))

    def test_each_rule_has_a_message(self):
        good = "| 1 | Sec | goal | `s/` | opus |"
        self.assertFault(lens_text([good.replace("opus", "haiku")], {1: "1. q"}), "model 'haiku'")
        self.assertFault(lens_text([good, good], {1: "1. q"}), "appears twice")
        self.assertFault(lens_text([good, "| 2 | T | g | `t/` | sonnet |"], {1: "1. q"}),
                         "lens 2 has a row and no brief")
        self.assertFault(lens_text([good], {1: "1. q", 3: "1. q"}), "lens 3 has a brief and no row")
        self.assertFault(lens_text([good], {1: "no numbered question here"}), "no numbered question")
        self.assertFault(lens_text([good, "| x | T | g | `t/` | sonnet |"], {1: "1. q"}), "not a number")
        self.assertFault(lens_text(["| 1 | Sec | goal | opus |"], {1: "1. q"}), "5 cells")
        self.assertFault(lens_text([good.replace("goal", "")], {1: "1. q"}), "needs a name and a goal")
        self.assertFault(lens_text([good], {1: "1. q"}) + "### Lens 1 \u2014 Again\n\n1. q\n", "two briefs")
        self.assertFault("# nothing here\n", "no lens table")

    def test_every_fault_is_named_at_once(self):
        good = "| 1 | Sec | goal | `s/` | opus |"
        with self.assertRaises(ValueError) as e:
            audit.parse_lenses(lens_text([good.replace("opus", "haiku"), "| 2 | T | g | `t/` | opus |"], {}))
        text = str(e.exception)
        self.assertIn("model 'haiku'", text)
        self.assertIn("lens 2 has a row and no brief", text)
        self.assertEqual(len(text.splitlines()), 2)

    def test_the_hyphen_forms_of_the_brief_heading(self):
        text = lens_text(None, {1: "1. a", 2: "1. b"}).replace("Lens 2 \u2014", "Lens 2 -")
        self.assertEqual(len(audit.parse_lenses(text)), 2)

    def test_the_shipped_lens_file_is_valid(self):
        lenses = audit.load_lenses()
        self.assertGreaterEqual(len(lenses), 5)
        for lens in lenses:
            self.assertTrue(lens["questions"], lens["name"])
            self.assertIn(lens["model"], audit.MODELS)
        names = " ".join(l["name"].lower() for l in lenses)
        for general in ("security", "concurrency", "error", "test", "drift"):
            self.assertIn(general, names)

    def test_missing_main_files(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "src", "auth"))
            os.makedirs(os.path.join(d, "app"))
            with open(os.path.join(d, "app", "main.py"), "w"):
                pass
            lens = {"files": ["src/", "src/auth/", "src/api/", "app/*.py", "app/*.go",
                              "Dockerfile", "app/**/*.py"]}
            self.assertEqual(audit.missing_paths(lens, d), ["src/api/", "app/*.go", "Dockerfile"])
            self.assertEqual(audit.missing_paths({"files": []}, d), [])

    def test_the_command_warns_but_still_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "l.md")
            with open(path, "w") as f:
                f.write(lens_text())
            with mock.patch.object(audit, "ROOT", d):
                os.makedirs(os.path.join(d, "src", "auth"))
                code, out = run(["lenses", "--file", path])
                self.assertEqual(code, 0)
                self.assertIn("warning: lens 1: no such file or folder: src/api/", out)
                self.assertIn("warning: lens 2: no such file or folder: tests/", out)
                self.assertNotIn("src/auth/\n", out)
                self.assertIn("edit the lens file to fit this project", out)
                code, out = run(["lenses", "--file", path, "--json"])
                self.assertEqual([l["missing"] for l in json.loads(out)], [["src/api/"], ["tests/"]])
                os.makedirs(os.path.join(d, "src", "api"))
                os.makedirs(os.path.join(d, "tests"))
                code, out = run(["lenses", "--file", path])
                self.assertNotIn("warning", out)

    def test_load_errors_name_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "lenses.md")
            with open(path, "w") as f:
                f.write("# empty\n")
            with self.assertRaisesRegex(ValueError, "lenses.md"):
                audit.load_lenses(path)
            with self.assertRaisesRegex(ValueError, "cannot read"):
                audit.load_lenses(os.path.join(d, "missing.md"))

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "l.md")
            with open(path, "w") as f:
                f.write(lens_text())
            code, out = run(["lenses", "--file", path])
            self.assertEqual(code, 0)
            self.assertIn("2 lenses", out)
            self.assertIn("1  opus (verifier sonnet)  Security: Act as someone else  [2 questions]", out)
            code, out = run(["lenses", "--file", path, "--json"])
            self.assertEqual([l["n"] for l in json.loads(out)], [1, 2])
            with open(path, "w") as f:
                f.write("# empty\n")
            code, out = run(["lenses", "--file", path])
            self.assertIn("no lens table", str(code))
            self.assertEqual(out, "")


class Labels(unittest.TestCase):
    def test_one_label_for_each_lens_and_the_fixed_set(self):
        lenses = audit.parse_lenses(lens_text())
        names = [n for n, _, _ in audit.audit_labels(lenses)]
        for want in ("audit", "audit:lens-1", "audit:lens-2", "audit:lens-sweep", "sev:critical",
                     "sev:high", "sev:medium", "sev:low", "audit:confirmed", "audit:plausible",
                     "audit:accepted-risk", "audit:fixed", "audit:fix", "audit:freeze"):
            self.assertIn(want, names)
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn("audit:lens-3", names)

    def test_every_label_a_finding_gets_exists(self):
        lenses = audit.parse_lenses(lens_text())
        names = {n for n, _, _ in audit.audit_labels(lenses)}
        for sev in audit.SEVERITIES[:4]:
            for verdict in ("confirmed", "plausible"):
                f = audit.parse_reports(block("F-2-1", "a.py:1", "x", sev=sev, extra=f"verdict: {verdict}\n"))[0]
                self.assertLessEqual(set(audit.labels(f)), names, (sev, verdict))

    def test_the_command_creates_through_scrum(self):
        seen = []
        with mock.patch.object(scrum, "ensure_labels", lambda wanted: seen.extend(wanted) or ["audit"]):
            code, out = run(["labels"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "created: audit")
        self.assertIn("audit:lens-1", [n for n, _, _ in seen])
        with mock.patch.object(scrum, "ensure_labels", lambda wanted: []):
            self.assertIn("all labels exist", run(["labels"])[1])


class Commands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def report(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_dedupe_writes_json_that_file_reads(self):
        r1, r2 = self.report("r1.md", "intro\n" + A + C), self.report("r2.md", B)
        out_json = os.path.join(self.tmp.name, "kept.json")
        code, out = run(["dedupe", r1, r2, "--json", out_json])
        self.assertEqual(code, 0)
        self.assertIn("3 findings, 2 after merging", out)
        self.assertIn("merged: F-3-1 into F-2-1", out)
        code, out = run(["file", out_json, "--dry-run", "--offline"])
        self.assertEqual(code, 0)
        self.assertIn("would file: [Audit] F-2-1: list route does not cap the page size", out)
        self.assertIn("2 to file, 0 already filed", out)

    def test_a_bad_report_exits_with_its_place(self):
        path = self.report("bad.md", "````finding\nid: F-1-1\n")
        code, out = run(["dedupe", path])
        self.assertIn("bad.md", str(code))
        self.assertIn("not closed", str(code))

    def test_fixed_dry_run_asks_nothing(self):
        with mock.patch.object(audit.ghlib, "api", side_effect=AssertionError("network")):
            code, out = run(["fixed", "12", "13", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["would close: #12 audit:fixed", "would close: #13 audit:fixed"])

    def test_fixed_labels_then_closes(self):
        calls = []
        with mock.patch.object(audit.ghlib, "api", lambda *a, **k: calls.append(a)):
            run(["fixed", "12"])
        self.assertEqual(calls[0], ("issues/12/labels", "POST", {"labels": ["audit:fixed"]}))
        self.assertEqual(calls[1][:2], ("issues/12", "PATCH"))
        self.assertEqual(calls[1][2]["state"], "closed")

    def test_offline_means_nothing_without_a_dry_run(self):
        # --offline skips the GitHub lookup only for a dry run. A real run
        # that skipped it would file a finding twice.
        path = self.report("r.md", A + C)
        made = []
        titles = ["[Audit] F-3-1: page size is not capped on the list route"]
        with mock.patch.object(audit, "gh_titles", lambda: titles), \
                mock.patch.object(audit, "gh_create", lambda *a: made.append(a)):
            code, out = run(["file", path, "--offline"])
        self.assertEqual([m[0] for m in made], ["[Audit] F-4-1: lost update under commit"])

    def test_file_skips_what_github_already_holds(self):
        path = self.report("r.md", A + C)
        made = []
        titles = ["[Audit] F-3-1: page size is not capped on the list route", "[WP-1] other"]
        with mock.patch.object(audit, "gh_titles", lambda: titles), \
                mock.patch.object(audit, "gh_create", lambda *a: made.append(a)):
            code, out = run(["file", path])
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0][0], "[Audit] F-4-1: lost update under commit")
        self.assertIn("1 filed, 1 already filed", out)


class WithTheDocs(unittest.TestCase):
    """The text that the agents read must ask for what the script reads."""

    def test_the_example_block_of_the_review_document_parses(self):
        doc = read("docs", "agentic", "adversarial-review.md")
        found = re.findall(r"`{5}\n(````finding\n.*?\n````)\n`{5}", doc, re.S)
        self.assertEqual(len(found), 1)
        f = audit.parse_reports(found[0])[0]
        self.assertEqual(f["id"], "F-3-1")

    def test_the_auditor_is_told_to_write_the_block_and_the_example_parses(self):
        text = read(".claude", "agents", "auditor.md")
        found = re.findall(r"(````finding\n.*?\n````)", text, re.S)
        self.assertEqual(len(found), 1, "auditor.md must show one finding block")
        audit.parse_reports(found[0])
        self.assertIn("audit.py", text)

    def test_the_runbook_names_every_command_of_the_script(self):
        text = read(".claude", "skills", "audit", "SKILL.md")
        for cmd in ("lenses", "labels", "dedupe", "file", "fixed"):
            self.assertRegex(text, rf"audit\.py {cmd}\b", cmd)

    def test_the_lens_file_names_its_checker(self):
        self.assertIn("audit.py lenses", read("docs", "agentic", "audit-lenses.md"))

    def test_the_review_document_links_to_the_lens_file_that_exists(self):
        doc = read("docs", "agentic", "adversarial-review.md")
        links = set(re.findall(r"\]\((audit-lenses\.md)\)", doc))
        self.assertEqual(links, {"audit-lenses.md"})
        self.assertTrue(os.path.isfile(os.path.join(
            ROOT, "docs", "agentic", "audit-lenses.md")))
        # every link of the document to a sibling file must resolve
        for target in re.findall(r"\]\(([\w.-]+\.md)\)", doc):
            self.assertTrue(os.path.isfile(os.path.join(
                ROOT, "docs", "agentic", target)), target)


W1 = {"number": 12, "title": "[Audit] wave-1 merge freeze", "url": "https://x/12"}
W2 = {"number": 13, "title": "[Audit] wave-2 merge freeze", "url": "https://x/13"}


class Freeze(unittest.TestCase):
    """`audit.py freeze`: the issue that merge-gate.py reads."""

    def run_freeze(self, argv, held=()):
        calls, out, err = [], io.StringIO(), io.StringIO()

        def api(path, method="GET", body=None, missing_ok=False):
            calls.append((path, method, body))
            return {"number": 99}
        with mock.patch.object(audit.ghlib, "open_freezes", return_value=list(held)), \
                mock.patch.object(audit.ghlib, "api", api), \
                mock.patch.object(scrum, "ensure_labels") as ensure, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = audit.main(["freeze", *argv])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue(), calls, ensure

    def test_the_title_is_the_one_the_gate_and_the_docs_name(self):
        self.assertEqual(audit.freeze_title("wave-1"), "[Audit] wave-1 merge freeze")

    def test_open_files_one_issue_with_the_freeze_label(self):
        code, out, _, calls, ensure = self.run_freeze(["open", "wave-1"])
        self.assertEqual(code, 0)
        path, method, body = calls[0]
        self.assertEqual((path, method), ("issues", "POST"))
        self.assertEqual(body["title"], "[Audit] wave-1 merge freeze")
        self.assertEqual(body["labels"], ["audit:freeze", "audit"])
        self.assertIn("audit.py freeze close wave-1", body["body"])
        self.assertIn("opened #99", out)
        self.assertEqual(ensure.call_args[0][0][0][0], "audit:freeze")

    def test_the_issue_it_files_is_a_freeze_for_the_gate(self):
        _, _, _, calls, _ = self.run_freeze(["open", "wave-1"])
        body = calls[0][2]
        issue = {"number": 99, "title": body["title"], "state": "open",
                 "labels": [{"name": n} for n in body["labels"]]}
        self.assertEqual([f["number"] for f in audit.ghlib.freezes_of([issue])], [99])

    def test_a_second_open_does_nothing(self):
        code, out, _, calls, ensure = self.run_freeze(["open", "wave-1"], held=[W1])
        self.assertEqual((code, calls), (0, []))
        self.assertIn("already open: #12", out)
        ensure.assert_not_called()

    def test_another_audits_freeze_does_not_count(self):
        _, _, _, calls, _ = self.run_freeze(["open", "wave-1"], held=[W2])
        self.assertEqual(len(calls), 1)

    def test_dry_run_changes_nothing(self):
        code, out, _, calls, ensure = self.run_freeze(["open", "wave-1", "--dry-run"])
        self.assertEqual((code, calls), (0, []))
        self.assertIn("would open: [Audit] wave-1 merge freeze", out)
        ensure.assert_not_called()
        code, out, _, calls, _ = self.run_freeze(["close", "wave-1", "--dry-run"], held=[W1])
        self.assertEqual((code, calls), (0, []))
        self.assertIn("would close: #12", out)

    def test_close_closes_only_the_named_freeze(self):
        code, out, _, calls, _ = self.run_freeze(["close", "wave-1"], held=[W1, W2])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [("issues/12", "PATCH",
                                  {"state": "closed", "state_reason": "completed"})])
        self.assertIn("close: #12", out)

    def test_close_with_a_wrong_name_fails_and_lists_the_open_ones(self):
        code, _, err, calls, _ = self.run_freeze(["close", "wave-9"], held=[W1])
        self.assertEqual((code, calls), (1, []))
        self.assertIn("no open freeze for wave-9", err)
        self.assertIn("#12", err)

    def test_close_with_no_freeze_fails(self):
        code, _, err, calls, _ = self.run_freeze(["close", "wave-1"])
        self.assertEqual((code, calls), (1, []))
        self.assertIn("(open: none)", err)

    def test_status_lists_the_open_freezes(self):
        code, out, _, calls, _ = self.run_freeze(["status"], held=[W1, W2])
        self.assertEqual((code, calls), (0, []))
        self.assertIn("#12 [Audit] wave-1 merge freeze https://x/12", out)
        self.assertIn("#13", out)
        code, out, _, _, _ = self.run_freeze(["status"])
        self.assertEqual((code, out.strip()), (0, "no audit merge freeze is open"))

    def test_open_and_close_need_a_name_and_a_sane_one(self):
        for argv in (["open"], ["close"], ["open", "wave 1"], ["open", ".x"], ["open", "a/b"]):
            code, _, _, calls, _ = self.run_freeze(argv)
            self.assertIsInstance(code, str, argv)
            self.assertEqual(calls, [], argv)

    def test_the_script_doc_names_the_commands(self):
        for text in ("freeze open NAME", "freeze close NAME", "freeze status"):
            self.assertIn(text, audit.__doc__)

    def test_help_lists_the_command(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            audit.main(["--help"])
        self.assertIn("freeze", out.getvalue())


def flat(*parts):
    """A kit file with its line breaks and indents folded to one space, so that
    a command that wraps across two lines still matches."""
    return " ".join(read(*parts).split())


class FreezeDocs(unittest.TestCase):
    """The text that the audit lead and the orchestrator read matches the code."""

    def test_the_review_document_names_the_label_and_every_command(self):
        doc = flat("docs", "agentic", "adversarial-review.md")
        self.assertIn(f"`{audit.ghlib.FREEZE_LABEL}`", doc)
        for cmd in ("freeze open <name>", "freeze close <name>", "freeze status"):
            self.assertIn(f"audit.py {cmd}", doc)
        self.assertIn("gate 6", doc)
        self.assertIn(f"`{audit.freeze_title('<name>')}`", doc)

    def test_the_audit_runbook_opens_before_the_tag_and_closes_after_triage(self):
        text = flat(".claude", "skills", "audit", "SKILL.md")
        self.assertIn("audit.py freeze open <name>", text)
        self.assertIn("audit.py freeze close <name>", text)
        self.assertLess(text.index("freeze open <name>"), text.index("tag `origin/main`"))
        self.assertLess(text.index("Tell the developer once"), text.index("freeze close <name>"))

    def test_the_process_text_lists_gate_6_and_the_label(self):
        text = flat("docs", "agentic", "process.md")
        self.assertIn("6. No audit holds the merge freeze", text)
        self.assertGreaterEqual(text.count(f"`{audit.ghlib.FREEZE_LABEL}`"), 3)

    def test_the_gate_docstring_lists_gate_6(self):
        gate = flat("scripts", "agentic", "merge-gate.py")
        self.assertIn("6. No audit merge freeze stays open", gate)
        self.assertIn(f"`{audit.ghlib.FREEZE_LABEL}`", gate)

    def test_the_orchestrator_runbook_knows_the_freeze_line(self):
        text = flat(".claude", "skills", "orchestrate", "SKILL.md")
        self.assertIn("A `freeze` line", text)
        self.assertIn(f"`{audit.ghlib.FREEZE_LABEL}`", text)

    def test_the_rules_for_every_session_name_the_freeze(self):
        # Install step 2 pastes AGENTS.agentic.md into AGENTS.md and
        # deletes it, so the installed rules live in AGENTS.md.
        text = flat("AGENTS.md")
        self.assertIn(f"`{audit.ghlib.FREEZE_LABEL}`", text)


if __name__ == "__main__":
    unittest.main()
