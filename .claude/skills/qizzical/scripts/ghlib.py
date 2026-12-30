"""The helpers that the scripts in this folder share: `gh`, `git`, the REST
paging, the issue-text readers, the audit
merge freeze, and the review verdict and CI state of a pull request.

Every script imports this module. No script copies it. No network at import.

    The repository is the `repo` setting of .qizzical/agentic.json, else
    SCRUM_REPO, else GITHUB_REPOSITORY (in CI), else the `origin` remote.

The closing lines are the leading lines of a PR body that are exactly
`Closes #N` (.claude/skills/qizzical/docs/process.md section 3.3).
`closing_lines` of records.py is the only parser of them.
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import SETTINGS  # noqa: E402
from records import ESCAPED, ID, MARKER, TITLE_ID, closing_lines, title_id  # noqa: E402,F401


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


# ---- the audit merge freeze ----------------------------------------------

# An open issue with this label holds the merge freeze of an audit
# (.claude/skills/qizzical/docs/adversarial-review.md, step 0). `audit.py freeze` opens and
# closes it. `merge-gate.py` fails every PR while one stays open.
FREEZE_LABEL = "audit:freeze"


def hours_between(a, b):
    """Hours from stamp `a` to stamp `b`."""
    f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (f(b) - f(a)).total_seconds() / 3600


def is_docs_only(files, settings=None):
    """True when every changed file matches the `docs_only` setting (section 4.6)."""
    pats = [re.compile(p) for p in (SETTINGS if settings is None else settings).get("docs_only") or []]
    return bool(files) and all(any(p.search(f) for p in pats) for f in files)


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


def failed_names(runs):
    """The names of the completed check runs with a non-green conclusion."""
    return {r["name"] for r in runs
            if r["status"] == "completed" and r["conclusion"] not in GREEN}


def ci_state(runs, annotations, base_runs=None):
    """("green" | "red" | "base-red" | "pending" | "out-of-minutes" | "none", detail).

    `base_runs` holds the check runs of the base branch's head, or None when
    unknown. A red check that also has a non-green conclusion there is
    already broken on the base, so no code change of the PR can fix it. When
    every red check is such a check, the state is "base-red" and the detail
    reads "CI already broken on main: <check>". Else the state is "red" and
    the detail names only the checks that the PR broke. An unknown base (None
    or no runs) never counts as broken.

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
    broken = failed_names(base_runs or [])
    own = [r for r in red if r["name"] not in broken]
    if not own:
        return "base-red", "CI already broken on main: " + ", ".join(
            sorted({r["name"] for r in red})) + " (the base fails it too)"
    return "red", "failed: " + ", ".join(
        f"{r['name']} ({r['conclusion']})" for r in sorted(own, key=lambda r: r["name"]))


# The CI job that runs pr-guard.py. It reads the Owned files of the issue when
# it starts, so a scope grant that comes later does not turn it green.
GUARD_JOB = "protected-paths"
GRANT = re.compile(r"\A\s*Scope granted:")


def last_grant(issues):
    """The time of the newest `Scope granted:` comment on the issues, or None."""
    return max((c["created_at"] for i in issues for c in pages(f"issues/{i}/comments")
                if GRANT.match(c.get("body") or "")), default=None)


def stale_guard(runs, granted_at):
    """The failed guard run that started before the grant, or None."""
    return next((r for r in runs
                 if r["name"].split(" / ")[-1] == GUARD_JOB and r["status"] == "completed"
                 and r["conclusion"] not in GREEN
                 and granted_at and (r.get("started_at") or granted_at) < granted_at), None)


def rerun_stale_guard(head, issues):
    """Re-run the guard job when it failed before the last scope grant.
    Returns (state, message). The state is "rerun", "running" (it started
    before the grant and has not ended), "failed" (GitHub refused), or
    "nothing"."""
    at = last_grant(issues)
    runs = api(f"commits/{head}/check-runs?per_page=100")["check_runs"] if at else []
    guard = stale_guard(runs, at)
    if guard is None:
        if any(r["name"].split(" / ")[-1] == GUARD_JOB and r["status"] != "completed" for r in runs):
            return "running", (f"{GUARD_JOB} still runs. If it fails on the files from before the "
                               "grant, `qizzical next` prints `rerun-guard`")
        return "nothing", f"no {GUARD_JOB} failure from before a scope grant"
    try:
        # The ID of a check run of GitHub Actions is the ID of its job.
        api(f"actions/jobs/{guard['id']}/rerun", "POST")
    except SystemExit as e:
        return "failed", f"could not re-run {GUARD_JOB} (job {guard['id']}): {e}"
    return "rerun", f"re-ran {GUARD_JOB}: it failed before the scope grant at {at}"


def ci_of(head, base=None, issues=()):
    """ci_state() of a head commit, read from GitHub (check runs, and the
    annotations of the failed ones). `base` is the base ref (a branch name):
    when the head is red, its check runs tell which red checks the base
    fails too. `issues` are the issues that the PR closes: when the guard
    failed before their last scope grant, and nothing else that the PR broke
    is red, the state is "stale-guard". No code change fixes it: the job
    needs a re-run."""
    runs = api(f"commits/{head}/check-runs?per_page=100")["check_runs"]
    notes = []
    for r in runs:
        if r["conclusion"] not in GREEN and r["output"].get("annotations_count"):
            notes += [a.get("message", "") for a in api(f"check-runs/{r['id']}/annotations")]
    state, base_runs = ci_state(runs, notes), None
    if state[0] == "red" and base:
        base_runs = api(f"commits/{base}/check-runs?per_page=100")["check_runs"]
        state = ci_state(runs, notes, base_runs)
    if state[0] == "red" and issues and any(r["name"].split(" / ")[-1] == GUARD_JOB for r in runs):
        at = last_grant(issues)
        guard = stale_guard(runs, at)
        if guard:
            why = f"{GUARD_JOB} ran before the scope grant at {at}; run `qizzical rerun-guard PR`"
            rest = ci_state([r for r in runs if r is not guard], notes, base_runs)
            return ("red", f"{rest[1]}; {why}") if rest[0] == "red" else ("stale-guard", why)
    return state


# ---- claims: work that an agent does now ---------------------------------

# A claim is a PR comment that `qizzical claim` posts just before the
# orchestrator starts an agent on the PR. `orchestrate-next.py` reads it, so
# it does not start a second agent for the same work. A WP start is claimed
# with the label `status:in-progress` instead.
#   review    a reviewer runs on head SHA. A verdict after it ends it.
#   fix       an implementer fixes head SHA. A push (a new head) ends it.
#   done      the fix round on head SHA ended with no commit (a PR body edit
#             or a reply only). It ends a fix claim and nothing else.
#   decision  the developer decides head SHA. `qizzical decide` adds the
#             result: `fix` (a fix round follows) or `overrule` (the
#             reviewer's changes stand aside; gates 2 and 3 pass). The
#             overrule outlasts a fix round with no commit
#             (standing_overrule).
#   release   the agent of the latest claim stopped without a result.
CLAIM = re.compile(r"\A\s*<!-- claim:(review|fix|done|decision|release) head=([0-9a-f]{7,40})"
                   r"(?: result=(fix|overrule))? -->")
CLAIM_HOURS = 3  # an older claim is stale: its agent is gone

# A developer remark on a PR (`qizzical remark`): work for the next fix round.
# An agent does what it says, so only a comment of a person with write access
# counts.
REMARK = re.compile(r"\A\s*<!-- remark -->")
WRITERS = {"OWNER", "MEMBER", "COLLABORATOR"}


def is_remark(comment):
    return bool(REMARK.match(comment.get("body") or "")) and \
        comment.get("author_association") in WRITERS


# The merge approval of the developer (`qizzical approve`, not --grant-only).
# It answers an escalation on the same head, so only a comment of a person with
# write access counts.
APPROVAL = re.compile(r"\A\s*<!-- approval head=([0-9a-f]{7,40}) -->")


def approval_after(comments, head, since):
    """True when a developer approval on `head` is newer than `since`."""
    for c in comments:
        m = APPROVAL.match(c.get("body") or "")
        if m and (not head or head.startswith(m.group(1))) and \
                c.get("author_association") in WRITERS and c["created_at"] > since:
            return True
    return False


def claim_body(kind, head, result=None, quote=None):
    tail = f" result={result}" if result else ""
    body = f"<!-- claim:{kind} head={head}{tail} -->\nqizzical claim: {kind}" + \
        (f", result {result}" if result else "") + "."
    if quote:
        body += "\n\nThe developer's answer, word for word:\n\n" + \
            "\n".join("> " + line for line in quote.splitlines())
    return body


def latest_claim(comments, head):
    """The latest claim comment on `head`, as dict(comment, kind, result), or
    None. A `release` or `done` claim, and a claim on another head, give None."""
    found = claims_on(comments, head)
    return None if not found or found[-1]["kind"] in ("release", "done") else found[-1]


def claims_on(comments, head):
    """The claim comments on `head`, oldest first, as dict(comment, kind,
    result). A `done` that does not follow a `fix` claim is left out: it must
    not end the claim of a reviewer or of the developer."""
    out = []
    for c in sorted(comments, key=lambda c: c["created_at"]):
        m = CLAIM.match(c.get("body") or "")
        if m and (not head or head.startswith(m.group(2))) and \
                (m.group(1) != "done" or (out and out[-1]["kind"] == "fix")):
            out.append(dict(c, kind=m.group(1), result=m.group(3)))
    return out


def standing_overrule(comments, head):
    """The developer's `overrule` claim that stands on `head`, or None. A fix
    round with no commit keeps it, however its claim ends: the code did not
    change. A later verdict, a later decision claim, or a `release` directly
    after the decision ends it. A new head has no claim of it."""
    over = previous = None
    for c in claims_on(comments, head):
        if c["kind"] == "decision":
            over = c if c["result"] == "overrule" else None
        elif c["kind"] == "release" and previous is over:
            over = None
        previous = c
    latest, _ = verdicts(comments)
    if over and all(v["created_at"] < over["created_at"] for v in latest.values()):
        return over
    return None


def fix_done_at(comments, head):
    """The time of the latest `done` claim on `head`, or None. An answer of
    the developer after it (`qizzical decide`) takes its place: None."""
    at = None
    for c in claims_on(comments, head):
        if c["kind"] == "done":
            at = c["created_at"]
        elif c["result"]:
            at = None
    return at


def newest_branch(prefix):
    """The remote branch that starts with `prefix` and has the newest commit,
    or None."""
    refs = api(f"git/matching-refs/heads/{urllib.parse.quote(prefix)}") or []
    shas = {r["ref"][len("refs/heads/"):]: r["object"]["sha"] for r in refs}
    if len(shas) < 2:
        return next(iter(shas), None)
    return max(shas, key=lambda b: api(f"commits/{shas[b]}")["commit"]["committer"]["date"])


def pushed_at(head, commit):
    """The time GitHub received the head commit: the first check suite on
    it. Without one, the committer date."""
    suites = api(f"commits/{head}/check-suites")["check_suites"]
    stamps = sorted(s["created_at"] for s in suites)
    return stamps[0] if stamps else commit["commit"]["committer"]["date"]


# A closing keyword with an issue number, anywhere in a PR body.
CLOSING = re.compile(r"\b(close[sd]?|fix(e[sd])?|resolve[sd]?)\b:?\s+#\d+", re.I)
COACH_BRANCH = "qi/coach-"


def is_coach_pr(pr):
    """True for a PR of the coach (section 9.3): its head branch starts with
    `qi/coach-` and its body closes no issue. No agent reviews it; the
    developer merges or closes it."""
    return ((pr.get("head") or {}).get("ref") or "").startswith(COACH_BRANCH) \
        and not CLOSING.search(pr.get("body") or "")


def developer_approval(labels, approved_reviews):
    """How the developer approved the merge, or None. The delegate's approve
    is not the developer's."""
    if "human-approved" in labels:
        return "label human-approved"
    if approved_reviews:
        return "approved by " + ", ".join(sorted(set(approved_reviews)))
    return None


def gate_human(labels, approved_reviews, l2=None, delegate=None, pushed_at=None):
    """Gate 4. `l2` and `delegate` are the latest L2 and D comments (from
    `verdicts`), or None; `pushed_at` is the time of the head commit.

    A D approve on the current head stands in for the developer, on
    `needs-human` and on any contract change. Else `needs-human` waits for
    the developer. A PR with the label
    `contract` changes a merged contract (section 6.3). The L2 reviewer
    judges it, and `contract=additive` in its approve marker stands in for
    the developer. `breaking`, no attribute, or a changes verdict needs the
    developer. A PR with both labels needs the developer."""
    if "needs-human" not in labels and "contract" not in labels:
        return True, "not needs-human"
    developer = developer_approval(labels, approved_reviews)
    if developer:
        return True, developer
    if delegate and delegate["verdict"] == "approve" and (pushed_at is None or delegate["created_at"] >= pushed_at):
        return True, "approved by the delegate review"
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
