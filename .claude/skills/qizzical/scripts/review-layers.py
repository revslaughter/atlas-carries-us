#!/usr/bin/env python3
"""Blocking findings per review layer on merged PRs.

    .claude/skills/qizzical/scripts/review-layers.py --since DATE [--json | --summary] [--by-layer] [--sample N --seed S]

Reads the merged PRs since DATE (YYYY-MM-DD, or YYYY-MM-DDTHH:MM in UTC for a
run that began at a time of day) and their `review:L1` and `review:L2`
comments through `gh api` (REST only, as .claude/skills/qizzical/scripts/ghlib.py does). It parses
the findings in the format of .claude/agents/pr-reviewer.md
(`N. [blocking:<category>] path:line - text`; the category is optional) and counts `blocking` and `nit` for each
layer, PR, and round (the Nth comment of that layer on the PR). It marks each
L2 comment as `orchestrator` or `agent`, by the text "Layer-2 review
(orchestrator)". It judges nothing: it counts.

Without --json it prints one line for each PR: the reviewer layers that ran,
the review rounds, the blocking and nit counts, the escalations (the
`status:escalated` labels that the WP issue received), and the dollars of the
WP's `<!-- tokens -->` record (an optional token-report.py) when one exists, else
`$-`. A line reads

    #957 Token report: show what the cache writes: L1+L2/agent, 2 rounds, b=2 n=0, esc=1, $4.31

--by-layer adds, under each line, the blocking and nit counts of each layer
and round. --json prints the rows (one per review comment). --summary prints,
in place of the lines, the three counts that the scrum standup uses: the PRs,
the share approved in the first round, and the escalations by reason (it
excludes --json and --sample). --sample N --seed S draws N random PRs with a
fixed seed.
"""
import argparse
import importlib.util
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import scrum  # noqa: E402

# The marker may arrive escaped (`&lt;!--`) when the comment tool escaped it.
MARKER = re.compile(r"\A\s*(?:<|&lt;)!--\s*review:(L[12])\b([^\n]*?)(?:-->|--&gt;)")
FINDING = re.compile(r"^\s*(?:\d+\.|[-*])\s*\[(blocking|nit)(?::[a-z0-9-]+)?\]", re.I | re.M)
ORCH = "Layer-2 review (orchestrator)"
VERDICT = re.compile(r"verdict=(approve|changes)")
SINCE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?Z?)?")
ESCALATED = "status:escalated"


def normalize_since(text):
    """`2026-11-16` or `2026-11-16T09:30` as a stamp that compares with the
    `merged_at` of the API (`2026-11-16T09:30:00Z`). Exits on any other text."""
    if not SINCE.fullmatch(text):
        sys.exit("--since must be YYYY-MM-DD or YYYY-MM-DDTHH:MM (UTC)")
    date, _, clock = text.partition("T")
    clock = clock.rstrip("Z") or "00:00"
    if len(clock) == 5:
        clock += ":00"
    return f"{date}T{clock}Z"


def parse_comment(body):
    """The counts of one comment, or None when it is not a review comment."""
    m = MARKER.match(body or "")
    if not m:
        return None
    layer = m.group(1)
    escaped = body.lstrip().startswith("&lt;")
    kinds = [k.lower() for k in FINDING.findall(body)]
    source = None
    if layer == "L2":
        source = "orchestrator" if ORCH in body else "agent"
    v = VERDICT.search(m.group(2))
    return {"layer": layer, "source": source, "blocking": kinds.count("blocking"),
            "nit": kinds.count("nit"), "escaped": escaped, "verdict": v.group(1) if v else None}


def rows_of(pr, comments):
    """One row per review comment of a PR, in time order, with its round."""
    rows, rounds = [], {}
    for c in sorted(comments, key=lambda c: c.get("created_at", "")):
        p = parse_comment(c.get("body"))
        if not p:
            continue
        rounds[p["layer"]] = rounds.get(p["layer"], 0) + 1
        rows.append({"pr": pr["number"], "title": pr.get("title", ""), "round": rounds[p["layer"]],
                     "at": c.get("created_at", ""), **p})
    return rows


def sample(prs, n, seed):
    if n is None or n >= len(prs):
        return prs
    return sorted(random.Random(seed).sample(prs, n), key=lambda p: p["number"])


def escalation_times(events):
    """The times at which a WP issue received the label `status:escalated`."""
    return sorted(e.get("created_at", "") for e in events
                  if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == ESCALATED)


def escalation_reason(rows):
    """Why a WP escalated, from the review rows up to that moment: `second L2
    changes` (two L2 comments with `changes`), `L2 needs decision` (the latest
    row is the first L2 `changes`), `3 fix rounds` (three `changes` verdicts),
    else `other`. A reason that no review row shows (a model escalation, a
    scope request) reads `other`."""
    changes = [r for r in rows if r.get("verdict") == "changes"]
    l2 = [r for r in changes if r["layer"] == "L2"]
    if len(l2) >= 2:
        return "second L2 changes"
    if l2 and rows[-1]["layer"] == "L2" and rows[-1].get("verdict") == "changes":
        return "L2 needs decision"
    if len(changes) >= 3:
        return "3 fix rounds"
    return "other"


def reasons_of(rows, times):
    """One reason for each escalation time of a PR."""
    return [escalation_reason([r for r in rows if r["at"] <= t]) for t in times]


def approved_first_round(rows):
    """True when no review comment of the PR said `changes`: every reviewer
    approved in the first round, so no fix round followed. None when the PR
    has no review comment."""
    return all(r.get("verdict") != "changes" for r in rows) if rows else None


def rounds_of(rows):
    """The review rounds of a PR: the highest round of any layer (a layer's
    round is the Nth comment of that layer). A trailing `changes` that no
    later comment answers adds none. 0 when the PR has no review comment."""
    return max((r["round"] for r in rows), default=0)


def recent_events(fetch, since):
    """The repository events on or after `since`. `fetch(page)` gives one page
    (100 events, newest first). Stops at the first page whose last event is
    older than `since`: deep pages are slow and GitHub refuses them (HTTP 422)."""
    out, page = [], 1
    while True:
        chunk = fetch(page)
        out += chunk
        if len(chunk) < 100 or chunk[-1].get("created_at", "") < since:
            return out
        page += 1


def choose_rows(row_sets, at):
    """Of the review rows of every PR that names a WP issue, those of the PR
    whose latest row on or before `at` is the newest: the PR whose review
    covers the escalation. [] when no PR has a row before `at`."""
    best, best_at = [], ""
    for rows in row_sets:
        before = [r["at"] for r in rows if r["at"] <= at]
        if before and max(before) > best_at:
            best, best_at = rows, max(before)
    return best


def window_escalations(events, since):
    """(issue number, time) of each `status:escalated` label event on or after
    `since`, from the repository event list, whatever the state of its PR."""
    return sorted((e["issue"]["number"], e["created_at"]) for e in events
                  if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == ESCALATED
                  and e.get("created_at", "") >= since and (e.get("issue") or {}).get("number"))


def layer_lines(rows):
    """The blocking and nit counts of each layer and round, one line each."""
    return [f"    {r['layer']}{'/' + r['source'] if r['source'] else ''} round {r['round']}: "
            f"b={r['blocking']} n={r['nit']} {r.get('verdict') or '-'}" for r in rows]


def run_line(pr, rows, escalations, cost):
    """The one line of a PR: layers, rounds, blocking and nit counts,
    escalations, and dollars (`$-` when no token record exists)."""
    layers = []
    for r in rows:
        tag = r["layer"] + (f"/{r['source']}" if r["source"] else "")
        if tag not in layers:
            layers.append(tag)
    dollars = f"${cost:.2f}" if cost is not None else "$-"
    return (f"#{pr['number']} {pr.get('title', '')[:40]}: {'+'.join(layers) or 'no review'}, "
            f"{rounds_of(rows)} rounds, b={sum(r['blocking'] for r in rows)} n={sum(r['nit'] for r in rows)}, "
            f"esc={escalations}, {dollars}")


def table(prs, rows, escalations=None, costs=None, by_layer=False):
    """One line for each PR, and with `by_layer` a line for each review
    comment under it. `escalations` and `costs` map a PR number to its
    escalation count and its dollars (a PR not in the map has 0 and none)."""
    escalations, costs = escalations or {}, costs or {}
    lines = []
    for pr in prs:
        mine = [r for r in rows if r["pr"] == pr["number"]]
        lines.append(run_line(pr, mine, escalations.get(pr["number"], 0), costs.get(pr["number"])))
        if by_layer:
            lines += layer_lines(mine)
    return "\n".join(lines)


def summary(prs, rows, reasons):
    """The counts of the scrum standup, as text: the PRs, the share approved
    in the first round (of the PRs with a review), and the escalations by reason."""
    reviewed = approved = 0
    for pr in prs:
        first = approved_first_round([r for r in rows if r["pr"] == pr["number"]])
        if first is not None:
            reviewed += 1
            approved += first
    share = f"{approved}/{reviewed} ({100 * approved // reviewed}%)" if reviewed else "no reviewed PRs"
    by = {}
    for r in reasons:
        by[r] = by.get(r, 0) + 1
    esc = ", ".join(f"{k} {v}" for k, v in sorted(by.items())) or "none"
    return (f"PRs: {len(prs)}\nApproved in the first round: {share}\n"
            f"Escalations by reason: {esc}")


def load_token_report():
    """The token-report.py beside this file, or None when a project removed
    it. It must have `parse_comment` and `wp_dollars`."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "token-report.py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("token_report", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wp_cost(tr, issue):
    """The dollars of the latest `<!-- tokens -->` record on a WP issue, or None."""
    if tr is None:
        return None
    rec = None
    for c in ghlib.pages(f"issues/{issue}/comments"):
        try:
            rec = tr.parse_comment(c.get("body")) or rec
        except ValueError:  # one bad token comment is no record
            continue
    return tr.wp_dollars(rec)[0] if rec else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", required=True,
                    help="merged on or after this UTC date (YYYY-MM-DD) or time (YYYY-MM-DDTHH:MM)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true")
    mode.add_argument("--summary", action="store_true", help="the counts of the scrum standup")
    ap.add_argument("--by-layer", action="store_true",
                    help="under each line, the blocking and nit counts of each layer and round")
    ap.add_argument("--sample", type=int)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    if a.summary and a.sample is not None:
        ap.error("--sample cannot go with --summary: escalations would cover every PR")
    since = normalize_since(a.since)
    prs = [p for p in scrum.fetch_merged_prs() if p["merged_at"] >= since]
    prs = sample(sorted(prs, key=lambda p: p["number"]), a.sample, a.seed)
    rows, escalations, reasons, costs = [], {}, [], {}
    tr = None if a.json or a.summary else load_token_report()
    for pr in prs:
        mine = rows_of(pr, ghlib.pages(f"issues/{pr['number']}/comments"))
        rows += mine
        if a.json or a.summary:
            continue
        for issue in ghlib.closing_lines(pr.get("body"))[:1]:
            escalations[pr["number"]] = len(escalation_times(ghlib.pages(f"issues/{issue}/events")))
            costs[pr["number"]] = wp_cost(tr, issue)
    if a.summary:
        # Escalations count by the date of the label event, not the PR merge.
        found = window_escalations(recent_events(
            lambda n: json.loads(ghlib.gh("api", f"repos/{ghlib.REPO}/issues/events?per_page=100&page={n}")),
            since), since)
        by_issue = {}
        if found:
            for p in ghlib.pages("pulls?state=all"):
                for n in ghlib.closing_lines(p.get("body"))[:1]:
                    by_issue.setdefault(n, []).append(p)
        cache = {}
        for issue, at in found:
            sets = []
            for p in by_issue.get(issue, []):
                if p["number"] not in cache:
                    cache[p["number"]] = rows_of(p, ghlib.pages(f"issues/{p['number']}/comments"))
                sets.append(cache[p["number"]])
            reasons += reasons_of(choose_rows(sets, at), [at])
    if a.json:
        print(json.dumps(rows, indent=2))
    elif a.summary:
        print(summary(prs, rows, reasons))
    else:
        print(table(prs, rows, escalations, costs, a.by_layer))


if __name__ == "__main__":
    main()
