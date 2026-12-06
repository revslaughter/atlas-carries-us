"""The helpers that the scripts in this folder share: `gh`, `git`, the REST
paging, the issue-text readers, the parser of the closing lines, the audit
merge freeze, and the review verdict and CI state of a pull request.

Every script imports this module. No script copies it. No network at import.

    The repository is the `repo` setting of .claude/agentic.json, else
    SCRUM_REPO, else GITHUB_REPOSITORY (in CI), else the `origin` remote.

The closing lines are the leading lines of a PR body that are exactly
`Closes #N` (docs/agentic/process.md section 3.3).
`closing_lines` is the only parser of them.
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import SETTINGS  # noqa: E402


def origin_repo():
    """"owner/name" of the `origin` remote, or "" when there is none."""
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True,
                             text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url) or \
        re.search(r"/git/([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else ""


REPO = (SETTINGS["repo"] or os.environ.get("SCRUM_REPO") or os.environ.get("GITHUB_REPOSITORY")
        or origin_repo())

# An issue ID such as WP-109, FH-4, Auth-26t, or WP-06a.
ID = r"[A-Za-z]+-\d+[a-z]?"
TITLE_ID = re.compile(rf"\[({ID})\]")

# `contract=additive|breaking` is optional. Only the L2 reviewer sets it, on a
# PR that changes a merged contract (section 6.3).
MARKER = re.compile(r"\A\s*<!-- review:(L[12]) verdict=(approve|changes)"
                    r"(?: contract=(additive|breaking))? -->")
ESCAPED = re.compile(r"&lt;!--\s*review:L[12]")
BILLING = re.compile(r"spending limit|billing|payments have failed|account is locked", re.I)
# Check run conclusions that are not a failure. A job that its `if:` skips
# is fine: `changes` decides which jobs run.
GREEN = {"success", "skipped", "neutral"}


# ---- gh and git ----------------------------------------------------------

def gh_run(*args, stdin=None):
    """Run `gh` and return the finished process."""
    return subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True)


def gh(*args, stdin=None):
    """Run `gh` and return stdout. Exit with a clear message on failure."""
    proc = gh_run(*args, stdin=stdin)
    if proc.returncode != 0:
        sys.exit(f"gh {' '.join(args[:3])} failed: {proc.stderr.strip()}")
    return proc.stdout


def pages(path):
    """All items of a list endpoint. Pages by hand: `gh --paginate` follows
    numeric-ID links that the cloud proxy refuses."""
    sep = "&" if "?" in path else "?"
    items, page = [], 1
    while True:
        chunk = json.loads(gh("api", f"repos/{REPO}/{path}{sep}per_page=100&page={page}"))
        items += chunk
        if len(chunk) < 100:
            return items
        page += 1


def api(path, method="GET", body=None, missing_ok=False):
    """One REST call on the repository. With `missing_ok`, a 404 gives None."""
    args = ["api", f"repos/{REPO}/{path}", "-X", method]
    if body is not None:
        args += ["--input", "-"]
    stdin = json.dumps(body) if body is not None else None
    if missing_ok:
        proc = gh_run(*args, stdin=stdin)
        if proc.returncode != 0:
            if "404" in proc.stderr:
                return None
            sys.exit(f"gh {' '.join(args[:3])} failed: {proc.stderr.strip()}")
        out = proc.stdout
    else:
        out = gh(*args, stdin=stdin)
    return json.loads(out) if out.strip() else None


def git(*args, cwd=None, check=True, env=None):
    """Run `git` and return the finished process (text, captured). With
    `check`, a failure raises CalledProcessError."""
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, check=check)


# ---- issue text ----------------------------------------------------------

def section(body, name):
    """The text under a `## name` or `### name` heading, or None."""
    m = re.search(rf"^#{{2,3}}\s+{re.escape(name)}\s*$", body or "", re.M | re.I)
    if not m:
        return None
    rest = body[m.end():]
    nxt = re.search(r"^#{2,3}\s", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def title_id(title):
    """The upper-cased [ID] at the start of a title, or None."""
    m = TITLE_ID.match(title)
    return m.group(1).upper() if m else None


def closing_lines(body):
    """The issue numbers of the leading `Closes #N` lines of a PR body: every
    leading line that is exactly `Closes #N`, up to the first other line."""
    nums = []
    for line in (body or "").lstrip().splitlines():
        m = re.fullmatch(r"Closes #(\d+)\s*", line)
        if not m:
            break
        nums.append(int(m.group(1)))
    return nums


# ---- the audit merge freeze ----------------------------------------------

# An open issue with this label holds the merge freeze of an audit
# (docs/agentic/adversarial-review.md, step 0). `audit.py freeze` opens and
# closes it. `merge-gate.py` fails every PR while one stays open.
FREEZE_LABEL = "audit:freeze"


def freezes_of(issues):
    """The open merge freezes in a list of issues (REST objects), as
    {"number", "title", "url"}. A pull request that carries the label does
    not count as a freeze."""
    return [{"number": i["number"], "title": i["title"], "url": i.get("html_url", "")}
            for i in issues
            if "pull_request" not in i and i.get("state", "open") == "open"
            and FREEZE_LABEL in {l["name"] for l in i.get("labels", [])}]


def open_freezes():
    """The open merge freezes on GitHub (one REST call). A failed call exits,
    so a caller that merges stops: it never reads "no freeze" by mistake."""
    label = urllib.parse.quote(FREEZE_LABEL, safe="")
    return freezes_of(pages(f"issues?state=open&labels={label}"))


# ---- review verdicts and CI state of a PR --------------------------------

def verdicts(comments):
    """The latest comment of each layer, as {"L1": comment, "L2": comment},
    and the URLs of comments with an escaped marker."""
    latest, escaped = {}, []
    for c in sorted(comments, key=lambda c: c["created_at"]):
        body = c.get("body") or ""
        m = MARKER.match(body)
        if m:
            latest[m.group(1)] = dict(c, verdict=m.group(2), contract=m.group(3))
        elif ESCAPED.search(body[:200]):
            escaped.append(c.get("html_url", "?"))
    return latest, escaped


def ci_state(runs, annotations):
    """("green" | "red" | "pending" | "out-of-minutes" | "none", detail).

    `annotations` holds the annotation messages of the failed runs. CI is out
    of minutes (section 4.10) when no run ran a step and some text names
    billing. The API gives no step count, so "ran no step" reads as: no run
    succeeded and every failed run failed with a billing annotation."""
    if not runs:
        return "none", "no check runs on the head commit"
    pending = [r["name"] for r in runs if r["status"] != "completed"]
    if pending:
        return "pending", "still running: " + ", ".join(sorted(pending))
    red = [r for r in runs if r["conclusion"] not in GREEN]
    if not red:
        # A draft PR runs no job: every check reads skipped. That is not a
        # pass (section 4.11). One job must have run.
        if not any(r["conclusion"] == "success" for r in runs):
            return "none", "no CI job ran (draft PR, or CI has not started)"
        return "green", f"{len(runs)} check runs green"
    if not any(r["conclusion"] == "success" for r in runs) and \
            any(BILLING.search(a) for a in annotations):
        return "out-of-minutes", "the failed runs name billing"
    return "red", "failed: " + ", ".join(
        f"{r['name']} ({r['conclusion']})" for r in sorted(red, key=lambda r: r["name"]))


def pushed_at(head, commit):
    """The time GitHub received the head commit: the first check suite on
    it. Without one, the committer date."""
    suites = api(f"commits/{head}/check-suites")["check_suites"]
    stamps = sorted(s["created_at"] for s in suites)
    return stamps[0] if stamps else commit["commit"]["committer"]["date"]


def gate_human(labels, approved_reviews, l2=None):
    """Gate 4. `l2` is the latest L2 comment (from `verdicts`), or None.

    `needs-human` always waits for the developer. A PR with the label
    `contract` changes a merged contract (section 6.3). The L2 reviewer
    judges it, and `contract=additive` in its approve marker stands in for
    the developer. `breaking`, no attribute, or a changes verdict needs the
    developer. A PR with both labels needs the developer."""
    if "needs-human" not in labels and "contract" not in labels:
        return True, "not needs-human"
    if "human-approved" in labels:
        return True, "label human-approved"
    if approved_reviews:
        return True, "approved by " + ", ".join(sorted(set(approved_reviews)))
    if "needs-human" in labels:
        return False, "needs-human and no human approval"
    if l2 and l2["verdict"] == "approve" and l2.get("contract") == "additive":
        return True, "contract change judged additive by L2"
    if l2 is None:
        why = "no L2 verdict"
    elif l2["verdict"] != "approve":
        why = f"L2 verdict is {l2['verdict']}"
    else:
        why = f"{l2.get('contract') or 'not classified'} by L2"
    return False, f"contract change ({why}) and no human approval"
