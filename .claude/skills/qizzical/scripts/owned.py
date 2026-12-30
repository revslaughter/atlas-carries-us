"""Read the "Owned files" section of a WP issue and match paths against it.

Used by .claude/skills/qizzical/scripts/l2-precheck.py and .claude/skills/qizzical/scripts/pr-guard.py.
No network. The test-file patterns come from .qizzical/agentic.json
(config.py).

An issue lists its files in backticks, mixed with prose:

    - `internal/ratelimit/*` (new)
    - `internal/service/auth.go`: the Begin functions only.
    - Tests for the above.
    - `docs/guide.md`: not owned.

A backticked token is a path when it holds a "/" or a file extension, or
is a name in NAMES (such as "Dockerfile"). A token with "*" is a glob
("**" crosses folders). A token that ends in "/" is a folder. A token with no "/" matches a file of that name in any folder.
A line that says "not owned" owns nothing.

The script cannot read prose such as "the TangentWorker file". It returns
those lines, so that a reviewer judges them.
"""
import fnmatch
import os
import posixpath
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
from config import SETTINGS  # noqa: E402

TICK = re.compile(r"`([^`\s]+)`")
# Common file types. A token such as `rate.Limiter` has a dot but is not a
# path. Add a type here when a project's owned files use another one.
EXT = re.compile(r"\.(go|mod|sum|ts|tsx|js|jsx|mjs|cjs|svelte|vue|css|scss|html|json|ya?ml|toml|"
                 r"md|txt|sh|py|rb|rs|java|kt|cs|swift|c|h|cpp|hpp|php|feature|example|sql|svg|png|"
                 r"lock|cfg|ini|env)$")
NOT_OWNED = re.compile(r"\bnot owned\b|\bdoes not change\b|\bdo not change\b", re.I)
TEST_FILE = re.compile("|".join(SETTINGS["test_files"]) or r"(?!)")
TEST_SOURCE = [(re.compile(a), b) for a, b in SETTINGS["test_source"]]
DEPS_FILES = set(SETTINGS["deps_files"])


# Files that have no extension by convention. Only these exact names count.
NAMES = {"Dockerfile", "Makefile"}


def is_path(token):
    return "/" in token or "*" in token or token in NAMES or bool(EXT.search(token))


# Words that show a line names files in prose, beside or instead of paths.
PROSE_NOUN = re.compile(r"\b(files?|repositor(y|ies)|checklist|folder|director(y|ies)|"
                        r"components?|modules?|tests? for)\b", re.I)
# A whole clause such as "Tests for the above." names no file beyond the listed
# ones (owns() covers their tests), so it gives the reviewer nothing to judge.
BACK_REF = re.compile(r"\s*([-*]\s+)?((and|plus)\s+)?((the|unit|new)\s+)*tests?\s+(for|of)\s+"
                      r"(the above( files?)?|these( files?)?|those( files?)?|them|"
                      r"the listed files?|the files? above)\s*[.:,]?\s*", re.I)
SENTENCE = re.compile(r"(?<=[.;])\s+(?=[A-Z])")
CLAUSE = re.compile(r"[;()]")


def clauses(sentence):
    """Split at ";" and parentheses outside backticks: a path such as
    `web/src/routes/(field)/+page.svelte` holds parentheses."""
    ticks = TICK.findall(sentence)
    masked = TICK.sub("`\0`", sentence)
    out = []
    for part in CLAUSE.split(masked):
        while "`\0`" in part:
            part = part.replace("`\0`", f"`{ticks.pop(0)}`", 1)
        out.append(part)
    return out
# "WP-136 (#619) owns `x`": the files of another WP.
OTHER_OWNS = re.compile(r"\b[A-Za-z]+-\d+[a-z]?\s*(\(#\d+\)\s*)?owns\b")


def parse(text):
    """(patterns, prose, mentions_tests) for the text of an Owned files
    section. Each pattern is a path, a glob, or a folder. `prose` holds the
    top-level lines that name files in words a script cannot match.

    A clause (split at ";" and parentheses) that says "not owned" or "does
    not change" owns nothing, and nor does a sentence that names the files
    of another WP ("WP-136 (#619) owns ...").
    Code fences and indented sub-bullets describe a file; they own
    nothing."""
    patterns, prose, fence = [], [], False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith("```"):
            fence = not fence
            continue
        if fence or not line or raw[:1] in (" ", "\t"):
            continue
        found, words = [], []
        for sent in SENTENCE.split(line):
            if OTHER_OWNS.search(sent):
                continue
            for clause in clauses(sent):
                if NOT_OWNED.search(clause):
                    continue
                found += [t.rstrip(":,.;") for t in TICK.findall(clause) if is_path(t)]
                if not BACK_REF.fullmatch(clause):
                    words.append(TICK.sub("", clause))
        patterns += found
        rest = " ".join(words)
        if (not found and words) or PROSE_NOUN.search(rest):
            prose.append(line.lstrip("-* ").strip())
    mentions_tests = bool(re.search(r"\btests?\b", text or "", re.I))
    return patterns, [p for p in prose if p], mentions_tests


def match(path, pattern):
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "*" in pattern:
        # fnmatch's "*" crosses "/" already; "**" then means the same.
        return fnmatch.fnmatchcase(path, pattern.replace("**", "*"))
    if "/" not in pattern:
        return posixpath.basename(path) == pattern
    return path == pattern or path.startswith(pattern.rstrip("/") + "/")


def partner(path):
    """The file that a test file tests, by the `test_source` setting:
    x_test.go -> x.go, a.test.ts -> a.ts, test_a.py -> a.py. None when no
    rule matches."""
    for rx, repl in TEST_SOURCE:
        if rx.search(path):
            return rx.sub(repl, path, count=1)
    return None


def owns(path, patterns, mentions_tests):
    """How the section owns `path`: "listed", "test of a listed file", or
    None when it does not."""
    if any(match(path, p) for p in patterns):
        return "listed"
    if TEST_FILE.search(path) and mentions_tests:
        twin = partner(path)
        if twin and any(match(twin, p) for p in patterns):
            return "test of a listed file"
        folder = posixpath.dirname(path) + "/"
        if any(posixpath.dirname(p.replace("*", "x")) + "/" == folder for p in patterns):
            return "test in a listed folder"
    return None


# ---- 1. owned files ------------------------------------------------------

def check_owned(files, issue_body, pr_body=None, new=()):
    """(findings, lines to judge). A file outside the Owned files is no
    finding when the PR body lists it under `## Extra files` (an implementer
    may change a file it needs and say why there); the reviewer judges the
    reason. A test file in `new` (the files that the PR adds) is free, as in the
    guard. The guard still holds tests, `protected` and `contract` files."""
    text = ghlib.section(issue_body, "Owned files")
    if text is None:
        return ["owned: the issue has no 'Owned files' section"], []
    patterns, prose, tests = parse(text)
    extra_text = ghlib.section(pr_body or "", "Extra files")
    extra = parse(extra_text)[0] if extra_text else []
    findings, unlisted, declared = [], [], []
    for f in files:
        if f in new and TEST_FILE.search(f):
            continue
        if f in DEPS_FILES and f not in text:
            findings.append(f"owned: {f} changed, but the section does not name it")
        elif f not in DEPS_FILES and owns(f, patterns, tests) is None:
            if owns(f, extra, False) is not None:
                declared.append(f"extra: {f} is declared under Extra files; judge its reason")
            elif prose:
                unlisted.append(f"{f} is not listed by path; check it against the prose above")
            else:
                findings.append(f"owned: {f} is not in the owned files")
    return findings, (prose + unlisted if unlisted else []) + declared
