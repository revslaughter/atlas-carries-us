#!/usr/bin/env python3
"""The repository's lessons: what its reviews keep finding, fed back to the
agents (.claude/skills/qizzical/docs/process.md, section 9.3).

    qizzical lessons tally [--since DATE] [--json]
    qizzical lessons check

Reviewers and the delegate tag each blocking finding with a category:

    1. [blocking:missing-test] src/x.py:42 - <defect>. <what fails>. <fix>.

`tally` reads the review comments since DATE (default: 60 days ago) and
counts each category by PR. It sorts every category into one of:

    new        in 2 or more PRs and no lesson yet: write one
    recurs     recurs after its lesson was written: the prose failed, make a
               check (a test, a lint rule, a guard line), then delete the lesson
    quiet      has a lesson and no finding since it: keep it until it expires
    expired    its lesson is past its expiry with no finding since: delete it
    once       in one PR only: nothing to do yet

`check` validates `.qizzical/lessons.md` and exits 1 on a problem. The file
holds at most MAX_LESSONS lessons, each in this form:

    ## missing-test
    A bug fix comes with a test that fails without the fix.
    Evidence: #12, #15. Written: 2026-12-10. Expires: 2027-03-10.

A category whose lesson became a check has a line at the start of a line:

    Checked: criterion 2026-12-10.

`tally` then counts only the findings after that date, so it does not ask for
the deleted lesson again.

The heading is the category. Implementers read the file before they start;
reviewers check each PR against it. The coach writes, renews and deletes
lessons from `tally`. Needs python3; `tally` needs an authenticated `gh`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import records  # noqa: E402

MAX_LESSONS = 15
FINDING = re.compile(r"\[blocking:([a-z0-9][a-z0-9-]*)\]")
VERDICT = re.compile(rf"\A\s*<!-- review:(?:{records.LAYERS}) verdict=")
HEAD = re.compile(r"^##\s+([a-z0-9][a-z0-9-]*)\s*$", re.M)
EVIDENCE = re.compile(r"Evidence:\s*([^.]*)\.")
WRITTEN = re.compile(r"Written:\s*(\d{4}-\d{2}-\d{2})")
EXPIRES = re.compile(r"Expires:\s*(\d{4}-\d{2}-\d{2})")
CHECKED = re.compile(r"^Checked:\s*([a-z0-9][a-z0-9-]*)\s+(\d{4}-\d{2}-\d{2})", re.M)


def lessons_path() -> str:
    import config
    return os.path.join(config.STATE, "lessons.md")


def parse_lessons(text: str) -> dict:
    """{category: {"text", "evidence", "written", "expires"}} from lessons.md."""
    out = {}
    heads = list(HEAD.finditer(text))
    for i, m in enumerate(heads):
        body = text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)].strip()
        ev, wr, ex = EVIDENCE.search(body), WRITTEN.search(body), EXPIRES.search(body)
        out[m.group(1)] = {
            "text": body,
            "evidence": re.findall(r"#(\d+)", ev.group(1)) if ev else [],
            "written": wr.group(1) if wr else None,
            "expires": ex.group(1) if ex else None,
        }
    return out


def problems(lessons: dict, raw: str) -> list[str]:
    """What is wrong with the file: too many lessons, a missing field, a repeat."""
    out = []
    names = HEAD.findall(raw)
    for n in sorted({n for n in names if names.count(n) > 1}):
        out.append(f"{n}: two lessons with one category")
    if len(lessons) > MAX_LESSONS:
        out.append(f"{len(lessons)} lessons: keep at most {MAX_LESSONS}; delete the quiet ones first")
    for name, l in lessons.items():
        for field in ("evidence", "written", "expires"):
            if not l[field]:
                out.append(f"{name}: no {field.capitalize()}: line")
    return out


def findings(comments: list[dict]) -> list[tuple[str, int, str]]:
    """(category, PR number, created_at) for each tagged blocking finding."""
    out = []
    for c in comments:
        body = c.get("body") or ""
        if not VERDICT.match(body):
            continue
        n = int(re.search(r"/(\d+)$", c.get("issue_url", "/0")).group(1))
        for cat in set(FINDING.findall(body)):
            out.append((cat, n, c["created_at"]))
    return out


def parse_checked(text: str) -> dict:
    """{category: date} from the `Checked:` lines of lessons.md."""
    return dict(sorted(CHECKED.findall(text), key=lambda m: m[1]))


def tally(found: list[tuple[str, int, str]], lessons: dict, today: str,
          checked: dict | None = None) -> list[dict]:
    """One row per category with a finding or a lesson, most urgent first.
    A finding up to the date in `checked` has its check and is not counted."""
    found = [f for f in found if not (checked and f[0] in checked and f[2][:10] <= checked[f[0]])]
    rows = {}
    for cat, n, at in found:
        r = rows.setdefault(cat, {"category": cat, "prs": set(), "last": ""})
        r["prs"].add(n)
        r["last"] = max(r["last"], at)
    for cat in lessons:
        rows.setdefault(cat, {"category": cat, "prs": set(), "last": ""})
    order = {"recurs": 0, "new": 1, "expired": 2, "quiet": 3, "once": 4}
    out = []
    for cat, r in rows.items():
        l = lessons.get(cat)
        after = sorted({n for c, n, at in found if c == cat and l and l["written"] and at[:10] > l["written"]})
        if l and after:
            status = "recurs"
        elif l and l["expires"] and l["expires"] < today:
            status = "expired"
        elif l:
            status = "quiet"
        elif len(r["prs"]) >= 2:
            status = "new"
        else:
            status = "once"
        out.append({"category": cat, "status": status, "prs": sorted(r["prs"]),
                    "since_lesson": after, "last": r["last"][:10],
                    "expires": l["expires"] if l else None})
    return sorted(out, key=lambda r: (order[r["status"]], -len(r["prs"]), r["category"]))


def line(r: dict) -> str:
    prs = ", ".join(f"#{n}" for n in r["prs"]) or "none"
    extra = {"recurs": f"; since the lesson: {', '.join(f'#{n}' for n in r['since_lesson'])}",
             "quiet": f"; expires {r['expires']}", "expired": f"; expired {r['expires']}"}.get(r["status"], "")
    return f"{r['status']:<8} {r['category']:<24} PRs {prs}{extra}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tally")
    t.add_argument("--since", default=None, help="YYYY-MM-DD (default: 60 days ago)")
    t.add_argument("--json", action="store_true")
    sub.add_parser("check")
    a = ap.parse_args(argv)
    path = lessons_path()
    raw = open(path).read() if os.path.exists(path) else ""
    lessons = parse_lessons(raw)
    if a.cmd == "check":
        bad = problems(lessons, raw)
        print("\n".join(bad) if bad else f"lessons: {len(lessons)} of at most {MAX_LESSONS}, all well formed")
        return 1 if bad else 0
    import ghlib
    since = a.since or (date.today() - timedelta(days=60)).isoformat()
    comments = ghlib.pages(f"issues/comments?since={since}T00:00:00Z&sort=created&direction=asc")
    today = datetime.now(timezone.utc).date().isoformat()
    rows = tally(findings(comments), lessons, today, parse_checked(raw))
    if a.json:
        print(json.dumps(rows, indent=2))
    else:
        print("\n".join(line(r) for r in rows) if rows else "lessons: no tagged findings and no lessons")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
