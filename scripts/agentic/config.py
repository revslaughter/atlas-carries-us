"""The project settings of the agentic scripts.

The settings live in `.claude/agentic.json` at the repository root. The
root is two folders above this file (`scripts/agentic/`), so a copy of the
scripts at another commit reads the settings of that commit. CI runs the
guard from the base commit for this reason: a PR cannot weaken the settings
that check it.

A missing file, or a missing key, takes the default below. A key that is
not in DEFAULTS is an error, so a typo does not pass in silence.

    repo            "owner/name". Empty: SCRUM_REPO, GITHUB_REPOSITORY, or
                    the `origin` remote, in that order.
    checks          The commands that an implementer and a reviewer run
                    before a push or a verdict, in order.
    test_files      Regular expressions. A changed file that matches one is
                    a test file (pr-guard rule "owned").
    test_source     [[regex, replacement], ...]: the file that a test file
                    tests, e.g. ["_test\\.go$", ".go"].
    skips           Regular expressions. An added line that matches one
                    adds a test skip (pr-guard rule "skip").
    protected       Regular expressions. A WP PR changes a matching file
                    only when its issue names the file by path.
    contract        Regular expressions. A PR that changes a matching file
                    closes an issue with the label `contract`.
    deps_files      File names whose merge conflict the orchestrator may
                    resolve itself (section 6.2); the review verdict stays.
    docs_only       Regular expressions. A PR whose every file matches one
                    needs no CI (merge gate 1).
    limit           The most implementers at once.
    run_limit       The most WPs that one run starts.
    default_model   The implementer model of a WP with no `model:` label.
    rules_files     The files that every agent reads at start.
    ci_jobs         The jobs of the local CI runner (local-ci.py), as a map
                    from a job name to an object with these keys, all
                    optional except `run`:
                      run    commands, run in order with `sh -c`. The first
                             failure ends the job.
                      paths  regular expressions. The job runs only when a
                             changed file matches one. With no `paths`, it
                             runs on every change that is not docs-only.
                      cwd    the folder to run in, relative to the root
                      needs  programs that must be on PATH. A missing one
                             makes the job read "not-run".
                      env    extra environment variables
                    Empty: one job `checks` runs the `checks` setting.
                    Mirror the jobs of your CI workflow here.
    ci_timeout      Minutes that one local CI command may run. Default 30.
    ci_failure_patterns
                    Regular expressions with one group: the name of a failing
                    test in a log. A failed command that names failing
                    tests also runs on the base. When the base fails every
                    one of them, the job reads "base-red", not "fail".
    token_prices    Dollars per million tokens, by model family:
                    {"opus": {"in": 5.0, "out": 25.0, "cache_read": 0.5}}.
                    A model name that holds a family name uses that row.
                    A model that matches no row is priced as the dearest
                    row, and the report marks it "?". Empty: the table in
                    token-report.py, which is dated and goes stale.
    token_prices_date
                    The date of `token_prices`, printed in the report.
    epic_protected  Regular expressions: the paths that only a `test/*`
                    branch may change on a PR into an `epic/*` branch
                    (pr-guard rule "epic", process section 8.4). A WP PR
                    that changes one also needs the issue to own it (rule
                    "owned"), as for a test file. Empty: no epic rule.
    testgate_file   The test gate file, such as "testgate.txt": one WP ID
                    on each line, "#" starts a comment (docs/agentic/
                    testgate.md). A WP PR adds only its own ID to it
                    (pr-guard rule "testgate"). Empty: no gate rule.
    testgate_skip   The text that starts the message of the gate's own skip,
                    such as "testgate:". An added line that holds it is not
                    a test skip (pr-guard rule "skip"). Empty: no
                    exception.
    testgate_env    The name of the environment variable that opens every
                    gate, such as "TESTGATE_STRICT". The local CI runner sets
                    it to "0" for a PR into an `epic/*` branch and to "1"
                    for any other base. Your CI workflow sets it the same
                    way. Empty: the runner sets nothing.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PATH = os.path.join(ROOT, ".claude", "agentic.json")

DEFAULTS = {
    "repo": "",
    "checks": [],
    "test_files": [r"(^|/)tests?/", r"_test\.[a-z]+$", r"\.(test|spec)\.[a-z]+$", r"(^|/)test_[^/]+\.py$"],
    "test_source": [[r"_test(\.[a-z]+)$", r"\1"], [r"\.(test|spec)(\.[a-z]+)$", r"\2"],
                    [r"(^|/)test_([^/]+\.py)$", r"\1\2"]],
    "skips": [r"\bt\.Skip(f|Now)?\(", r"\b(it|test|describe)\.skip\(", r"@pytest\.mark\.skip",
              r"@unittest\.skip", r"\bxit\("],
    "protected": [r"^\.github/", r"^\.claude/", r"^scripts/agentic/"],
    "contract": [],
    "deps_files": [],
    "docs_only": [r"\.md$"],
    "limit": 6,
    "run_limit": 6,
    "default_model": "sonnet",
    "rules_files": ["AGENTS.md"],
    "ci_jobs": {},
    "ci_timeout": 30,
    "ci_failure_patterns": [r"^\s*--- FAIL: (\S+)",              # go test
                            r"^FAILED (\S+)",                     # pytest -rf
                            r"^(?:FAIL|ERROR): (.+?)\s*$",        # unittest
                            r"^\s*(?:FAIL|\u00d7)\s+(\S.*?)\s*$"],  # vitest, jest
    "token_prices": {},
    "token_prices_date": "",
    "epic_protected": [],
    "testgate_file": "",
    "testgate_skip": "",
    "testgate_env": "",
}


def load(path=None):
    """The settings: DEFAULTS, overlaid with the file at `path`."""
    path = path or PATH
    out = dict(DEFAULTS)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        unknown = sorted(set(data) - set(DEFAULTS))
        if unknown:
            raise SystemExit(f"{path}: unknown keys {', '.join(unknown)}")
        out.update(data)
    return out


SETTINGS = load()
