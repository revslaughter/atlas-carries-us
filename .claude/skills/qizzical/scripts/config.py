"""The project settings of the qizzical scripts.

The settings live in `.qizzical/agentic.json` at the repository root. The
scripts sit in `.claude/skills/qizzical/scripts/`, four folders below the root,
so a copy of the scripts at another commit reads the settings of that commit. CI runs the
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
    contract_charter
                    [[regex, "docs/charter/NAME.md"], ...]: an owned file
                    that matches `contract` and a regex here needs the mapped
                    charter file in Owned files, else the scrum closure check
                    warns. Default []: off.
    shared_threshold
                    An integer. The scrum closure check warns when a provider
                    relates more than this many `callers` or `shared` files to
                    an owned file. Default 0: off.
    deps_files      File names. A merge of the base that resolves only these
                    files keeps the review verdict (section 6.2).
    docs_only       Regular expressions. A PR whose every file matches one
                    needs no CI (merge gate 1).
    limit           Concurrency: the most implementers at once.
    cycle_limit     Volume: the most WPs that one cycle starts (process
                    section 1). `next --since` counts them. The old name
                    `run_limit` still works.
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
    code_index      "auto" (default): codeindex.py uses Universal Ctags when it
                    is on PATH. "off": it does nothing. Any other value is an
                    error.
    testgate_env    The name of the environment variable that opens every
                    gate, such as "TESTGATE_STRICT". The local CI runner sets
                    it to "0" for a PR into an `epic/*` branch and to "1"
                    for any other base. Your CI workflow sets it the same
                    way. Empty: the runner sets nothing.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)   # the skill folder: docs/ and templates/ live here


def _installed_scripts():
    """The installed scripts folder, or None in the source tree. A repo can
    link `.claude/skills/qizzical` to a source tree (this repo does). Python
    then imports this module from the link's target, so the path of the
    script that runs (argv[0]) decides too."""
    for p in (HERE, os.path.dirname(os.path.abspath(sys.argv[0] or "."))):
        if p.replace(os.sep, "/").endswith(".claude/skills/qizzical/scripts"):
            return p
    return None


INSTALLED_AT = _installed_scripts()
INSTALLED = INSTALLED_AT is not None
if INSTALLED:
    # four folders below the repository root: .claude/skills/qizzical/scripts
    ROOT = os.environ.get("QIZZICAL_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(INSTALLED_AT))))
    STATE = os.path.join(ROOT, ".qizzical")          # settings and the project's own records
    AGENTS = os.path.join(ROOT, ".claude", "agents")
else:
    # the qizzical source tree (tests): the skill folder stands in for a repository
    ROOT = os.environ.get("QIZZICAL_ROOT") or SKILL
    STATE = os.path.join(SKILL, "templates", "qizzical")
    AGENTS = os.path.join(SKILL, "agents")
PATH = os.path.join(STATE, "agentic.json")

DEFAULTS = {
    "repo": "",
    "checks": [],
    "test_files": [r"(^|/)tests?/", r"_test\.[a-z]+$", r"\.(test|spec)\.[a-z]+$", r"(^|/)test_[^/]+\.py$"],
    "test_source": [[r"_test(\.[a-z]+)$", r"\1"], [r"\.(test|spec)(\.[a-z]+)$", r"\2"],
                    [r"(^|/)test_([^/]+\.py)$", r"\1\2"]],
    "skips": [r"\bt\.Skip(f|Now)?\(", r"\b(it|test|describe)\.skip\(", r"@pytest\.mark\.skip",
              r"@unittest\.skip", r"\bxit\("],
    "protected": [r"^\.github/", r"^\.claude/", r"^\.qizzical/"],
    "contract": [],
    "contract_charter": [],
    "shared_threshold": 0,
    "deps_files": [],
    "docs_only": [r"\.md$"],
    "limit": 6,
    "cycle_limit": 6,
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
    "code_index": "auto",
}

CODE_INDEX_MODES = ("auto", "off")
RENAMED = {"run_limit": "cycle_limit"}  # old key: new key


def load(path=None):
    """The settings: DEFAULTS, overlaid with the file at `path`."""
    path = path or PATH
    out = dict(DEFAULTS)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for old, new in RENAMED.items():
            if old in data:
                data.setdefault(new, data[old])
                del data[old]
        unknown = sorted(set(data) - set(DEFAULTS))
        if unknown:
            raise SystemExit(f"{path}: unknown keys {', '.join(unknown)}")
        out.update(data)
    if out["code_index"] not in CODE_INDEX_MODES:
        raise SystemExit(f'{path}: code_index must be "auto" or "off", not {out["code_index"]!r}')
    cc = out["contract_charter"]
    if not (isinstance(cc, list) and all(isinstance(x, (list, tuple)) and len(x) == 2
                                         and all(isinstance(y, str) for y in x) for x in cc)):
        raise SystemExit(f'{path}: contract_charter must be a list of [regex, "file"] pairs')
    st = out["shared_threshold"]
    if isinstance(st, bool) or not isinstance(st, int) or st < 0:
        raise SystemExit(f"{path}: shared_threshold must be an integer, 0 or more, not {st!r}")
    return out


SETTINGS = load()
