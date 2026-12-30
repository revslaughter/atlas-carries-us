"""Closure of a WP's Owned files: files the code relates to an owned file.

A WP that changes `x.go` also changes the existing `x_test.go`, and
pr-guard holds an existing test unless the issue names it. A scope grant
for such a test is avoidable: the plan can name it.

A provider returns, for a file, the related files as (path, reason, source)
tuples. The reasons are `tests`, `callers`, `charter`, `shared`. A provider
that is absent is skipped. The naming-convention provider needs no index tool; the
ctags provider (closure_ctags.py) needs Universal Ctags. No network.

    closure.py FILE...      print the related files of each FILE
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codeindex  # noqa: E402
import config  # noqa: E402
import owned  # noqa: E402
from closure_ctags import Ctags  # noqa: E402

REASONS = ("tests", "callers", "charter", "shared")


def tracked_files():
    """The files of the checkout (`git ls-files`), as paths from the root of the
    repository, or [] outside a repo."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--full-name", "--", ":/"],
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return []
    return [f for f in out.stdout.split("\0") if f]


class Naming:
    """Sibling tests by the `test_source` rule of owned.py."""
    name = "naming"

    def available(self):
        return True

    def related(self, path, files):
        if owned.TEST_FILE.search(path):
            return []
        return [(f, "tests", self.name) for f in files
                if f != path and owned.TEST_FILE.search(f) and owned.partner(f) == path]


PROVIDERS = [Naming(), Ctags()]


def related(path, files=None, providers=None):
    """(path, reason, source) for each file that a provider relates to `path`.
    A provider that is absent, or fails, is skipped."""
    files = tracked_files() if files is None else files
    out = []
    for p in PROVIDERS if providers is None else providers:
        try:
            if not p.available():
                continue
            out += list(p.related(path, files))
        except Exception:  # a broken optional provider must not stop the check
            continue
    return out


def owned_contracts(owned_text, contract=None, files=None):
    """The tracked files that match a `contract` regex and that the Owned files
    text owns. pr-guard fails a change to one unless the issue has the label
    `contract`. A new file is not tracked, so it is not in the result. A test
    that only shares a folder with an owned file is not in it either."""
    contract = config.SETTINGS["contract"] if contract is None else contract
    if not contract:
        return []
    patterns, _prose, tests = owned.parse(owned_text)
    files = tracked_files() if files is None else files
    return [f for f in files
            if any(re.search(c, f) for c in contract)
            and owned.owns(f, patterns, tests) in ("listed", "test of a listed file")]


def missing_tests(owned_text, files=None, providers=None):
    """Warning lines: an owned non-test file whose existing test the Owned
    files text does not name. A new test file needs no entry, so only files
    in `files` count."""
    patterns, _prose, _tests = owned.parse(owned_text)
    files = tracked_files() if files is None else files
    out = []
    for pat in patterns:
        if "*" in pat or pat.endswith("/") or owned.TEST_FILE.search(pat):
            continue
        for path, reason, source in related(pat, files, providers):
            if reason == "tests" and not any(owned.match(path, p) for p in patterns):
                out.append(f"closure: {pat} has an existing test {path} "
                           f"not in Owned files ({source})")
    return out


def _plain_paths(owned_text):
    patterns, _prose, _tests = owned.parse(owned_text)
    return [p for p in patterns if "*" not in p and not p.endswith("/")], patterns


def charter(owned_text, contract=None, mapping=None):
    """Warning lines: an owned contract file whose charter file (the first
    `mapping` pair that matches it) the Owned files text does not name.
    `mapping` is [[regex, charter file], ...]; default: `contract_charter`."""
    contract = config.SETTINGS["contract"] if contract is None else contract
    mapping = config.SETTINGS["contract_charter"] if mapping is None else mapping
    paths, patterns = _plain_paths(owned_text)
    out = []
    for path in paths:
        if not any(re.search(c, path) for c in contract):
            continue
        for rx, target in mapping:
            if re.search(rx, path):
                if not any(owned.match(target, p) for p in patterns):
                    out.append(f"closure: {path} is a contract file; "
                               f"its charter {target} is not in Owned files")
                break
    return out


def shared(owned_text, files=None, providers=None, threshold=None):
    """Warning lines: an owned file that a provider relates to more than
    `threshold` files with reason `callers` or `shared`. 0: off."""
    threshold = config.SETTINGS["shared_threshold"] if threshold is None else threshold
    if threshold <= 0:
        return []
    paths, _patterns = _plain_paths(owned_text)
    files = tracked_files() if files is None else files
    out = []
    for path in paths:
        rel = [r for r in related(path, files, providers) if r[1] in ("callers", "shared")]
        if len(rel) > threshold:
            sources = ", ".join(sorted({r[2] for r in rel}))
            out.append(f"closure: {path} is used by {len(rel)} files, over {threshold} "
                       f"({sources}); list it in Owned files or say why not")
    return out


def main():
    args = sys.argv[1:]
    paths = args
    top = codeindex.toplevel()
    if top:  # tracked_files() gives root paths, and the providers open them
        paths = [codeindex.rel(top, a) for a in args]
        os.chdir(top)
    for arg, name in zip(args, paths):
        for path, reason, source in related(name):
            print(f"{arg}\t{reason}\t{path}\t{source}")


if __name__ == "__main__":
    main()
