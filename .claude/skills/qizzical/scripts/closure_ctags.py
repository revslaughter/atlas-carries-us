"""Closure provider over Universal Ctags: tests that name the owned module and a symbol of it.

A symbol alone is not enough: common names (`main`, `name`) occur in unrelated tests.
The test must also name the module (its file stem, as a whole word).

Provider interface of closure.py: `name`, `available()`, `related(path, files)`.
Skipped when ctags is absent or `code_index` is "off". No network.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codeindex  # noqa: E402
import owned  # noqa: E402

MIN_SYMBOL = 4


class Ctags:
    """Test files whose text names a symbol that an owned file defines."""
    name = "ctags"

    def available(self):
        return codeindex.state()[0] == "ready"

    def outline(self, path):
        """Symbol names that the index lists for PATH."""
        top = codeindex.toplevel()
        cmd = codeindex.find_ctags()
        tags = codeindex.ensure(top, cmd) if top and cmd else None
        if not tags:
            return []
        want = codeindex.rel(top, path)
        return [t["name"] for t in codeindex.read_tags(tags) if t["file"] == want]

    def read(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()

    def related(self, path, files):
        if owned.TEST_FILE.search(path):
            return []
        symbols = sorted({s for s in self.outline(path) if len(s) >= MIN_SYMBOL})
        if not symbols:
            return []
        rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(s) for s in symbols) + r")(?!\w)")
        stem = os.path.splitext(os.path.basename(path))[0]
        mod = re.compile(r"(?<!\w)" + re.escape(stem) + r"(?!\w)")
        out = []
        for f in files:
            if f == path or not owned.TEST_FILE.search(f) or owned.partner(f) == path:
                continue  # a sibling test is the naming provider's
            try:
                text = self.read(f)
            except OSError:
                continue
            if mod.search(text) and rx.search(text):
                out.append((f, "tests", self.name))
        return out
