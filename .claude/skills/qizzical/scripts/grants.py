#!/usr/bin/env python3
"""Measure scope grants of a repository (read-only), and label each by rule.

    .claude/skills/qizzical/scripts/grants.py collect --repo OWNER/REPO [--since DATE] [--json]
    .claude/skills/qizzical/scripts/grants.py table   --repo OWNER/REPO [--since DATE]
    .claude/skills/qizzical/scripts/grants.py table   --from-json FILE

A scope grant (`qizzical approve ... --paths`, process section 6.4) is the
developer's answer to "the Owned files list was incomplete". This script
counts them and asks how many were knowable at plan time. It changes
nothing on GitHub: it only reads, through `gh api`.

collect reads the `Scope granted:` comments through the parser of
decisions.py. Per WP (an issue whose title starts with [ID]) it keeps the
Owned files, the files of the PR that closes the WP, the base commit of
that PR, and the times of request and approval. DATE is YYYY-MM-DD or
YYYY-MM-DDTHH:MM in UTC. With --since, only WPs created at or after DATE are
counted, and so are their grants. The default is every WP.

Caveats, so that nobody reads more into a figure than it holds:
- Owned files "at claim time" are the issue body now, minus the bullets that
  `qizzical approve` added for a grant. GitHub keeps no edit history of an
  issue body through REST.
- The request time is the creation of the PR that closes the WP, when that PR
  came before the grant. A grant "before a PR" has no recorded request, so its
  time to approve is empty.
- A WP closed by more than one PR uses the merged one, else the newest.

Rule stage categories (CATEGORIES). Each granted file gets exactly one:

    existing-test  a test file that the PR modified (not added), whose
                   source file (owned.partner) is in the Owned files. The
                   plan could have named it.
    charter        a `docs/charter/*.md` file, when the same PR changed a
                   `contract` file (the `contract` setting).
    other          the rest. Not "genuine": the rule stage cannot tell.

`existing-test` and `charter` are the avoidable share by rule. The
categories are UNVALIDATED until a judge stage and a hand-labeled sample give
an agreement figure; the table says so. Do not report a rate without it.
Add a category to CATEGORIES (and to classify) so that a later cycle reuses
the list.

table prints, per repo: grants per WP (a WP with no grant counts in the
denominator), the share of granted files by category, unused owned files
(listed, never touched by the PR; read them beside the avoidable share, so
that padding shows up), the approve rate (grants over grants and
`Scope denied:`), and the time to approve.

Needs python3 and an authenticated `gh`.
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decisions  # noqa: E402
import ghlib  # noqa: E402
import owned  # noqa: E402
from config import SETTINGS  # noqa: E402

CATEGORIES = ("existing-test", "charter", "other")
AVOIDABLE = ("existing-test", "charter")
CHARTER = re.compile(r"^docs/charter/[^/]+\.md$")
TICK = re.compile(r"`([^`\s]+)`")
ON_PR = re.compile(r"\bon PR #(\d+)")
UNVALIDATED = ("Categories are rule-stage only and UNVALIDATED: there is no judge stage and no "
               "agreement figure with hand labels yet. Do not report these shares as rates.")


def parse_time(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def granted_paths(text):
    """The backticked paths of a `Scope granted:` text, up to the first
    sentence end that follows them: the reason is not a path."""
    head = text.split(". ", 1)[0]
    return [t.rstrip(":,.;") for t in TICK.findall(head) if owned.is_path(t)]


def classify(path, patterns, pr_files):
    """The rule-stage category of one granted file. `patterns` are the Owned
    files at claim time; `pr_files` is {path: status} of the closing PR."""
    status = pr_files.get(path)
    if owned.TEST_FILE.search(path) and status not in (None, "added"):
        twin = owned.partner(path)
        if twin and any(owned.match(twin, p) for p in patterns):
            return "existing-test"
    if CHARTER.match(path) and any(re.search(rx, f) for rx in SETTINGS["contract"] for f in pr_files):
        return "charter"
    return "other"


def owned_at_claim(body, granted):
    """The Owned files patterns of an issue body, without the paths that a
    scope grant added to it."""
    patterns = owned.parse(ghlib.section(body, "Owned files"))[0]
    return [p for p in patterns if p not in set(granted)]


def unused(patterns, pr_files):
    """The owned patterns that no file of the PR matches."""
    return [p for p in patterns if not any(owned.match(f, p) for f in pr_files)]


def pick_pr(prs):
    """The merged PR, else the newest one."""
    if not prs:
        return None
    merged = [p for p in prs if p.get("merged_at")]
    return max(merged or prs, key=lambda p: p["created_at"])


def build(issues, comments, prs, pr_files, since="0000"):
    """The WP records. `issues` and `prs` are REST objects, `comments` the
    issue comments, `pr_files` maps a PR number to [{filename, status}]. No
    network: `collect` fetches, this joins."""
    by_issue = {}
    for p in prs:
        for n in ghlib.closing_lines(p.get("body")):
            by_issue.setdefault(n, []).append(p)
    found = decisions.collect(comments, "0000")
    wps = {}
    for i in sorted(issues, key=lambda i: i["number"]):
        if i.get("pull_request") or i["created_at"] < since or not ghlib.title_id(i["title"]):
            continue
        wps[i["number"]] = {"number": i["number"], "id": ghlib.title_id(i["title"]),
                            "title": i["title"], "_body": i.get("body") or "",
                            "grants": [], "denied": 0}
    for d in found:
        wp = wps.get(d["number"])
        if not wp:
            continue
        if d["kind"] == "scope-deny":
            wp["denied"] += 1
        elif d["kind"] == "scope-grant":
            wp["grants"].append(d)
    for n, wp in wps.items():
        body = wp.pop("_body")
        pr = pick_pr(by_issue.get(n, []))
        files = {f["filename"]: f["status"] for f in pr_files.get(pr["number"], [])} if pr else {}
        paths = [p for g in wp["grants"] for p in granted_paths(g["text"])]
        patterns = owned_at_claim(body, paths)
        wp.update(owned=patterns, pr=pr["number"] if pr else None,
                  base=pr["base"]["sha"] if pr else None, pr_files=sorted(files),
                  unused=unused(patterns, files) if pr else [])
        wp["grants"] = [grant_record(g, patterns, files, pr) for g in wp["grants"]]
    return [wps[n] for n in sorted(wps)]


def grant_record(d, patterns, files, pr):
    """One grant: its files with categories, its times in seconds."""
    pr_at = pr["created_at"] if pr else None
    n = ON_PR.search(d["text"])
    requested = pr_at if pr_at and pr_at <= d["at"] and (n is None or int(n.group(1)) == pr["number"]) else None
    secs = int((parse_time(d["at"]) - parse_time(requested)).total_seconds()) if requested else None
    return {"at": d["at"], "url": d["url"], "requested_at": requested, "seconds_to_approve": secs,
            "files": [{"path": p, "category": classify(p, patterns, files)}
                      for p in granted_paths(d["text"])]}


def denied_total(wps):
    return sum(w["denied"] for w in wps)


def duration(secs):
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if secs >= size:
            return f"{secs / size:.1f}{unit}"
    return f"{secs}s"


def median(values):
    v = sorted(values)
    if not v:
        return None
    mid = len(v) // 2
    return v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2


def table(wps, repo=""):
    """The baseline table of a list of WP records, as text."""
    grants = [g for w in wps for g in w["grants"]]
    files = [f for g in grants for f in g["files"]]
    out = [f"Scope grants: {repo or 'repo'}", ""]
    out.append(f"WPs: {len(wps)}; WPs with a grant: {sum(1 for w in wps if w['grants'])}; "
               f"grants: {len(grants)}; granted files: {len(files)}")
    out.append(f"Grants per WP: {len(grants) / len(wps):.2f}" if wps else "Grants per WP: n/a (no WPs)")
    out.append("Share of granted files by category:")
    for c in CATEGORIES:
        n = sum(1 for f in files if f["category"] == c)
        out.append(f"  {c}: {n} ({100 * n / len(files):.0f}%)" if files else f"  {c}: 0")
    if files:
        av = sum(1 for f in files if f["category"] in AVOIDABLE)
        out.append(f"Avoidable by rule: {av} of {len(files)} ({100 * av / len(files):.0f}%)")
    pads = [(w, w["unused"]) for w in wps if w["unused"]]
    out.append(f"Unused owned files: {sum(len(u) for _, u in pads)} in {len(pads)} of "
               f"{sum(1 for w in wps if w['pr'])} WPs with a PR")
    for w, u in pads:
        out.append(f"  #{w['number']} {w['id']}: " + ", ".join(u))
    asked = len(grants) + denied_total(wps)
    out.append(f"Approve rate: {len(grants)} of {asked} ({100 * len(grants) / asked:.0f}%)"
               if asked else "Approve rate: n/a (no grant or denial)")
    times = [g["seconds_to_approve"] for g in grants if g["seconds_to_approve"] is not None]
    out.append(f"Time to approve: median {duration(median(times))}, max {duration(max(times))} "
               f"(n={len(times)} of {len(grants)}; a grant before a PR has no recorded request)"
               if times else "Time to approve: n/a (no grant with a recorded request)")
    out += ["", UNVALIDATED]
    return "\n".join(out)


def collect(repo, since=None):
    """Fetch and join. Read-only."""
    if repo:
        ghlib.REPO = repo
    when = decisions.since_arg(since) if since else "0000"
    issues = ghlib.pages("issues?state=all")
    comments = ghlib.pages("issues/comments?sort=created&direction=asc")
    prs = ghlib.pages("pulls?state=all")
    wps = build(issues, comments, prs, {}, when)
    needed = {w["pr"] for w in wps if w["pr"]}
    files = {n: ghlib.pages(f"pulls/{n}/files") for n in sorted(needed)}
    return build(issues, comments, prs, files, when)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("collect", "table"):
        p = sub.add_parser(name)
        p.add_argument("--repo", help="OWNER/REPO (default: the repository of the settings)")
        p.add_argument("--since")
        if name == "collect":
            p.add_argument("--json", action="store_true")
        else:
            p.add_argument("--from-json", help="a file written by `collect --json`")
    args = ap.parse_args()
    if args.cmd == "table" and args.from_json:
        with open(args.from_json) as fh:
            wps = json.load(fh)
    else:
        wps = collect(args.repo, args.since)
    repo = args.repo or ghlib.REPO
    if args.cmd == "collect" and args.json:
        json.dump(wps, sys.stdout, indent=1)
        print()
    elif args.cmd == "collect":
        for w in wps:
            pr = f"PR #{w['pr']} base {w['base'][:9]}" if w["pr"] else "no PR"
            print(f"#{w['number']} {w['id']}: {len(w['grants'])} grants, {pr}")
            for g in w["grants"]:
                t = duration(g["seconds_to_approve"]) if g["seconds_to_approve"] is not None else "n/a"
                print(f"  {g['at']} approve {t}: " + ", ".join(f"{f['path']} [{f['category']}]" for f in g["files"]))
    else:
        print(table(wps, repo))


if __name__ == "__main__":
    main()
