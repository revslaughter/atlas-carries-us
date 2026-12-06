#!/usr/bin/env python3
"""Tests for scripts/agentic/pr-body.py. No network.

    python3 -B scripts/agentic/test_pr_body.py
"""
import importlib.util
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pb = load("pr_body", "pr-body.py")
l2 = load("l2", "l2-precheck.py")

TEMPLATE = """Closes #

<!--
Rules: docs/agentic/pull-requests.md
-->

## Summary

- 

## Not met

<!-- Criteria that this PR does not meet. -->

## Checks

<!-- The commands you ran. -->

- 
"""

TITLE = "[WP-147] Implementers: generate the PR body"


class PrBody(unittest.TestCase):
    def build(self):
        return pb.build(719, TITLE, TEMPLATE)

    def test_title_and_first_line(self):
        title, body = self.build()
        self.assertEqual(title, TITLE)
        self.assertEqual(body.splitlines()[0], "Closes #719")

    def test_sections_in_order(self):
        _, body = self.build()
        heads = re.findall(r"^## (.*)$", body, re.M)
        self.assertEqual(heads, ["Summary", "Not met", "Checks"])

    def test_placeholders(self):
        _, body = self.build()
        self.assertEqual(body.count(pb.PLACEHOLDER), 3)

    def test_closing_check_passes(self):
        title, body = self.build()
        found = l2.check_closes(title, body, lambda n: TITLE if n == 719 else None)
        self.assertEqual(found, [])

    def test_real_template_keeps_sections(self):
        with open(pb.TEMPLATE, encoding="utf-8") as f:
            real = f.read()
        want = re.findall(r"^## (.*)$", real, re.M)
        _, body = pb.build(719, TITLE, real)
        self.assertEqual(re.findall(r"^## (.*)$", body, re.M), want)

    def test_real_template_fits_the_length_rule(self):
        # docs/agentic/pull-requests.md section 4: at most 25 lines, not counting
        # comments. The empty skeleton must leave room.
        with open(pb.TEMPLATE, encoding="utf-8") as f:
            real = f.read()
        body = pb.build(719, TITLE, real)[1]
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        lines = [ln for ln in body.splitlines() if ln.strip()]
        self.assertLessEqual(len(lines), 12)


if __name__ == "__main__":
    unittest.main()
