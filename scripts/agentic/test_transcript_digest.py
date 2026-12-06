#!/usr/bin/env python3
"""Tests for scripts/agentic/transcript-digest.py. No network.

    python3 -B scripts/agentic/test_transcript_digest.py
"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("td", os.path.join(HERE, "transcript-digest.py"))
td = importlib.util.module_from_spec(spec)
spec.loader.exec_module(td)


def dev(text, at="2026-11-20T10:00:00Z"):
    return {"type": "user", "timestamp": at, "sessionId": "s1",
            "message": {"role": "user", "content": text}}


def call(i, name, inp, at="2026-11-20T10:01:00Z", text=None):
    content = [{"type": "tool_use", "id": i, "name": name, "input": inp}]
    if text:
        content.insert(0, {"type": "text", "text": text})
    return {"type": "assistant", "timestamp": at, "sessionId": "s1",
            "message": {"model": "m-1", "role": "assistant", "content": content}}


def result(i, body="ok", error=False, at="2026-11-20T10:01:05Z"):
    return {"type": "user", "timestamp": at, "sessionId": "s1",
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": i, "content": body, "is_error": error}]}}


class Digest(unittest.TestCase):
    def setUp(self):
        self.recs = [
            dev("Run /orchestrate"),
            call("a", "Bash", {"command": "scripts/agentic/scrum.py snapshot"}, text="Starting."),
            result("a"),
            call("b", "Bash", {"command": "gh pr ready 12"}, at="2026-11-20T10:30:00Z"),
            result("b", "GraphQL is blocked", error=True, at="2026-11-20T10:30:01Z"),
            dev("No. Use the REST route for ready, not gh pr ready.", at="2026-11-20T10:31:00Z"),
            {"type": "user", "isMeta": True, "message": {"content": "meta"}},
            dev("<system-reminder>x</system-reminder>"),
        ]
        self.out = td.digest(self.recs)

    def test_header(self):
        self.assertIn("Session: s1", self.out)
        self.assertIn("Models: m-1", self.out)

    def test_developer_messages_only(self):
        self.assertIn("Use the REST route", self.out)
        self.assertIn("Messages from the developer: 2", self.out)
        self.assertNotIn("meta", self.out.split("## Timeline")[0].split("developer", 1)[1])

    def test_failed_call_shows_result(self):
        self.assertIn("Failed tool calls: 1", self.out)
        self.assertIn("FAILED: GraphQL is blocked", self.out)

    def test_gap(self):
        self.assertIn("Gap of 10 min or more", self.out)

    def test_said(self):
        self.assertIn("SAID: Starting.", self.out)

    def test_repeats(self):
        recs = []
        for i in range(3):
            recs += [call(str(i), "Bash", {"command": "sleep 60"}), result(str(i))]
        self.assertIn("Repeated 3 times: Bash: sleep 60", td.digest(recs))

    def test_cut_keeps_fixed_parts(self):
        recs = [dev("keep me")]
        for i in range(400):
            recs += [call(str(i), "Bash", {"command": f"echo {i} " + "x" * 100}), result(str(i))]
        out = td.digest(recs, max_chars=5000)
        self.assertIn("keep me", out)
        self.assertIn("characters of the timeline cut", out)
        self.assertLess(len(out), 6000)

    def test_subagents(self):
        sub = [call("z", "Read", {"file_path": "/a"}), result("z", error=True)]
        out = td.digest(self.recs, subagents=[("agent-1", sub)])
        self.assertIn("agent-1: 1 tool calls, 1 failed", out)

    def test_subagent_failed_call_detail(self):
        err = "boom " + "e" * 200
        sub = [call("z", "Bash", {"command": "git checkout -- x.pyc"}), result("z", err, error=True),
               call("y", "Read", {"file_path": "/ok"}), result("y")]
        out = td.digest(self.recs, subagents=[("agent-1", sub)])
        self.assertIn("agent-1: 2 tool calls, 1 failed", out)
        self.assertIn("FAILED Bash: git checkout -- x.pyc", out)
        self.assertIn(td.short(err, 120), out)
        self.assertNotIn(err[:130], out)
        self.assertNotIn("/ok", out)

    def test_subagent_failures_respect_max_chars(self):
        subs = []
        for n in range(25):
            recs = []
            for k in range(8):
                i = f"{n}-{k}"
                recs += [call(i, "Bash", {"command": f"cmd {i} " + "c" * 100}),
                         result(i, "e" * 300, error=True)]
            subs.append((f"agent-{n}", recs))
        out = td.digest(self.recs, max_chars=5000, subagents=subs)
        self.assertLessEqual(len(out), 5000 + 1500)
        self.assertRegex(out, r"… \d+ failed calls cut")
        self.assertIn("agent-24: 8 tool calls, 8 failed", out)


class Files(unittest.TestCase):
    def test_read_skips_bad_lines(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write(json.dumps(dev("hi")) + "\nnot json\n")
        try:
            self.assertEqual(len(td.read(f.name)), 1)
        finally:
            os.unlink(f.name)

    def test_latest(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
            folder = os.path.join(home, ".claude", "projects", td.project_folder(cwd))
            os.makedirs(folder)
            old, new = os.path.join(folder, "a.jsonl"), os.path.join(folder, "b.jsonl")
            for p in (old, new):
                open(p, "w").close()
            os.utime(old, (1, 1))
            self.assertEqual(td.latest(home=home, cwd=cwd), new)

    def test_projects_dir(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
            # No transcripts anywhere: the folder of the current folder, which may not exist.
            want = os.path.join(home, ".claude", "projects", td.project_folder(cwd))
            self.assertEqual(td.projects_dir(home=home, cwd=cwd), want)
            os.makedirs(want)
            open(os.path.join(want, "a.jsonl"), "w").close()
            self.assertEqual(td.projects_dir(home=home, cwd=cwd), want)
            self.assertEqual(td.latest(home=home, cwd=cwd), os.path.join(want, "a.jsonl"))

    def test_project_folder(self):
        self.assertEqual(td.project_folder("/home/me/my.repo"), "-home-me-my-repo")


if __name__ == "__main__":
    unittest.main()
