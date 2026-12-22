#!/usr/bin/env python3
"""Tokens per merged WP, from the Claude Code transcripts on this machine.

    .claude/skills/qizzical/scripts/token-report.py wp --issue N --pr M [--pr M2] [--post]
    .claude/skills/qizzical/scripts/token-report.py summary [--since YYYY-MM-DD]

`wp` adds up the tokens that one WP cost, and counts its fix rounds:

1. Agents: each subagent transcript whose first prompt names the issue or
   a PR (`WP-NN, issue #N.`, `Review PR #M.`, `L2 review PR #M.`). Its
   role comes from the prompt: implementer, reviewer (L1), reviewer-l2, or
   test-author.
2. Orchestrator: each API response of a main session whose tool calls
   name the issue or a PR. Beside it the record holds `session_total`, a
   map from each session ID to the totals of every response of that
   session. A reader gets the cost of a session from it, never by adding
   the `orchestrator` shares of several WPs.
3. Fix rounds: the number of `review:L1` comments on the PRs, minus one.

With --post, and when a transcript names the WP, the record goes on the WP
issue as a comment with the marker `<!-- tokens -->`, so it outlives the
cloud container. `summary` reads
those comments back from the WP issues closed since a date (default: 30
days ago).

Claude Code writes the main transcript to
~/.claude/projects/<project>/<session>.jsonl and each subagent to
<session>/subagents/agent-<id>.jsonl (docs: code.claude.com/docs/en/sub-agents).
One API response can span several lines; the script counts each message ID
once. --projects sets the folder. The default is the folder of the git root
of the current folder, as for transcript-digest.py. Run the script from the
folder where the orchestrator session started.

Prices come from the `token_prices` setting of .qizzical/agentic.json, else
from the table DEFAULT_PRICES of records.py.
"""
import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import records  # noqa: E402
import scrum  # noqa: E402
from config import SETTINGS  # noqa: E402

MARKER = records.TOKENS_MARKER
parse_comment = records.parse_tokens
FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
SHORT = {"input_tokens": "in", "cache_creation_input_tokens": "cache_write",
         "cache_read_input_tokens": "cache_read", "output_tokens": "out"}
L1 = re.compile(r"\A\s*<!-- review:L1 verdict=")


def default_projects():
    """The transcript folder of this checkout. transcript-digest.py owns the
    rule, so the two scripts always agree on the folder."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transcript-digest.py")
    spec = importlib.util.spec_from_file_location("transcript_digest", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.projects_dir()


def responses(path):
    """One record per API response: {"model", "effort", "usage", "text"}.
    `text` holds the tool inputs and text of the response, to match WPs."""
    out = {}
    with open(path) as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("type") != "assistant":
                continue
            m = d.get("message", {})
            key = m.get("id") or d.get("requestId") or d.get("uuid")
            rec = out.setdefault(key, {"model": m.get("model"), "effort": d.get("effort"),
                                       "usage": m.get("usage") or {}, "text": "",
                                       "id": key})
            rec["usage"] = m.get("usage") or rec["usage"]
            for block in m.get("content") or []:
                if block.get("type") == "tool_use":
                    rec["text"] += json.dumps(block.get("input")) + "\n"
                elif block.get("type") == "text":
                    rec["text"] += block.get("text", "") + "\n"
    return list(out.values())


def first_prompt(path):
    with open(path) as f:
        for line in f:
            d = json.loads(line)
            if d.get("type") == "user":
                c = d.get("message", {}).get("content")
                if isinstance(c, list):
                    c = " ".join(b.get("text", "") for b in c if isinstance(b, dict))
                return c or ""
    return ""


PRICES, PRICES_DATE = records.price_table(SETTINGS)


def total(recs):
    t = {SHORT[k]: 0 for k in FIELDS}
    t["cache_write_1h"] = 0
    t["n"] = 0
    for r in recs:
        t["n"] += 1
        for k in FIELDS:
            t[SHORT[k]] += int(r["usage"].get(k) or 0)
        cc = r["usage"].get("cache_creation") or {}
        t["cache_write_1h"] += int(cc.get("ephemeral_1h_input_tokens") or 0)
    return t


def dollars(t, model, prices=None):
    """(cost, note) of a token total. note is "" or a mark for the row:
    `old` (no cache_write_1h: every write priced at 1.25 times) and `?`
    (unknown model: the dearest price, an upper bound)."""
    row, known = records.price_row(model, prices or PRICES)
    marks = [] if known else ["?"]
    if t.get("cache_write_1h") is None:
        marks.append("old")
    return records.cost(t, row), ",".join(marks)


def names(text, issue, prs):
    """True when a prompt or tool call names the issue or one of the PRs."""
    for n in [issue, *prs]:
        if re.search(rf"(#|/pulls?/|/issues/|\"(pullNumber|issue_number|pr)\":\s*){n}\b", text):
            return True
    return False


ROLE_LABEL = {"implementer": "impl", "reviewer": "l1", "reviewer-l2": "l2",
              "test-author": "test", "other": "othe"}


def role_label(role):
    """The short role name of the summary table."""
    return ROLE_LABEL.get(role, role[:4])


def role_of(prompt):
    if re.match(r"\s*L2 review PR #\d+", prompt):
        return "reviewer-l2"
    if re.match(r"\s*Review PR #\d+", prompt):
        return "reviewer"
    if re.search(r"\btests?\b", prompt, re.I) and re.search(r"issue #\d+", prompt):
        return "test-author"
    if re.search(r"issue #\d+", prompt):
        return "implementer"
    return "other"


def wp_record(projects, issue, prs):
    agents, orch, session_ids, by_session, seen = [], [], [], {}, set()
    seen_msgs = set()  # a response that two main transcripts both hold counts once
    for main in sorted(glob.glob(os.path.join(projects, "*.jsonl"))):
        recs = responses(main)
        mine = [r for r in recs if names(r["text"], issue, prs)]
        if mine:
            sid = os.path.splitext(os.path.basename(main))[0]
            session_ids.append(sid)
            for r in mine:
                if r["id"] not in seen_msgs:
                    seen_msgs.add(r["id"])
                    orch.append(r)
            by_session[sid] = total(recs)
        sub = os.path.join(os.path.splitext(main)[0], "subagents", "agent-*.jsonl")
        for path in sorted(glob.glob(sub)):
            agent_id = os.path.basename(path)
            if agent_id in seen:  # the same subagent under two sessions
                continue
            prompt = first_prompt(path)
            if not names(prompt, issue, prs):
                continue
            seen.add(agent_id)
            recs = responses(path)
            models = sorted({r["model"] for r in recs if r["model"]})
            efforts = sorted({str(r["effort"]) for r in recs if r["effort"]})
            agents.append({"role": role_of(prompt), "model": ",".join(models),
                           "effort": ",".join(efforts), **total(recs)})
    models = sorted({r["model"] for r in orch if r["model"]})
    return {"session_ids": session_ids, "orchestrator_model": ",".join(models),
            "agents": agents, "orchestrator": total(orch), "session_total": by_session}


def issue_labels(issue):
    """The model:*, effort:*, and needs-L2 labels of an issue."""
    out = []
    for lab in issue.get("labels") or []:
        name = lab["name"] if isinstance(lab, dict) else lab
        if name.startswith(("model:", "effort:")) or name == "needs-L2":
            out.append(name)
    return sorted(out)


def fix_rounds(prs):
    count = 0
    for n in prs:
        count += sum(1 for c in ghlib.pages(f"issues/{n}/comments") if L1.match(c.get("body") or ""))
    return max(count - 1, 0)


def cmd_wp(args):
    issue = ghlib.api(f"issues/{args.issue}")
    found = wp_record(args.projects, args.issue, args.pr)
    if args.post and not found["session_ids"] and not found["agents"]:
        print(f"token-report: no transcript names #{args.issue}")
        return
    rec = {"wp": ghlib.title_id(issue["title"]), "issue": args.issue, "prs": args.pr,
           "rounds": fix_rounds(args.pr), "labels": issue_labels(issue), **found}
    line = json.dumps(rec)
    print(line)
    if args.post:
        body = f"{MARKER}\n```json\n{line}\n```{scrum.FOOTER}"
        ghlib.api(f"issues/{args.issue}/comments", "POST", {"body": body})


def wp_dollars(rec):
    """(cost, notes) of one WP: agents by their model, orchestrator by its."""
    cost, note = dollars(rec["orchestrator"], rec.get("orchestrator_model"))
    notes = set(note.split(",")) if note else set()
    for a in rec["agents"]:
        c, n = dollars(a, a["model"])
        cost += c
        if n:
            notes.update(n.split(","))
    return cost, ",".join(sorted(notes))


def session_totals(rec):
    """The totals of a record by session ID. An old record has no
    session_total: its orchestrator plus orchestrator_unattributed is the
    total of one session, named by session_key."""
    if "session_total" in rec:
        return rec["session_total"]
    t = {k: rec["orchestrator"][k] + rec.get("orchestrator_unattributed", {}).get(k, 0)
         for k in SHORT.values()}
    t["n"] = 0
    return {session_key(rec): t}


def merge_sessions(recs):
    """For each session ID, its totals from the record where n is largest."""
    out = {}
    for r in recs:
        for sid, t in session_totals(r).items():
            if sid not in out or t.get("n", 0) > out[sid].get("n", 0):
                out[sid] = t
    return out


def session_key(rec):
    ids = rec.get("session_ids")
    return sorted(ids)[0] if ids else f"old-{rec['issue']}"


def default_since(today=None):
    """The date 30 days before `today`, as YYYY-MM-DD."""
    return ((today or datetime.date.today()) - datetime.timedelta(days=30)).isoformat()


def cmd_summary(args):
    rows = []
    for i in ghlib.pages(f"issues?state=closed&labels=wp&since={args.since}T00:00:00Z"):
        if "pull_request" in i or not i["comments"]:
            continue
        for c in ghlib.pages(f"issues/{i['number']}/comments"):
            rec = parse_comment(c["body"])
            if rec:
                rows.append(rec)
    groups = {}
    for r in rows:
        groups.setdefault(session_key(r), []).append(r)
    print(f"Prices of {PRICES_DATE} (the token_prices setting, else DEFAULT_PRICES). "
          f"Marks: old = no cache_write_1h, writes at 1.25 times; ? = unknown model, "
          f"the dearest price.")
    grand = 0.0
    sessions = merge_sessions(rows)

    def session_line(sid):
        st = sessions.get(sid)
        if st is None:
            print(f"\nsession {sid}: no session total (no main transcript names the WP)")
            return
        print(f"\nsession {sid}: n={st.get('n', 0):,} in={st['in']:,} "
              f"cache_write={st['cache_write']:,} cache_read={st['cache_read']:,} "
              f"out={st['out']:,}")

    for key in sorted(groups):
        recs = sorted(groups[key], key=lambda r: r["issue"])
        session_line(key)
        print(f"  {'WP':<10} {'issue':>5} {'rounds':>6} {'orch n':>7} {'orch model':<20} "
              f"{'$':>8}  agents")
        for r in recs:
            cost, note = wp_dollars(r)
            grand += cost
            models = ",".join(sorted({f"{role_label(a['role'])}:{a['model'].replace('claude-', '')}"
                                      f"/{a['effort'] or '?'}" for a in r["agents"]}))
            om = (r.get("orchestrator_model") or "?").replace("claude-", "")
            print(f"  {r['wp'] or '?':<10} {r['issue']:>5} {r['rounds']:>6} "
                  f"{r['orchestrator'].get('n', 0):>7,} {om:<20} {cost:>8.2f}"
                  f"{('  [' + note + ']') if note else ''}  {models}")
    rest = [sid for sid in sorted(sessions) if sid not in groups]
    if rest:
        print("\nother sessions (head no group):")
        for sid in rest:
            session_line(sid)
    if rows:
        print(f"\n{len(rows)} WPs, ${grand:,.2f} in WP shares")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--projects", help="the transcript folder (default: that of the git root)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("wp")
    w.add_argument("--issue", type=int, required=True)
    w.add_argument("--pr", type=int, action="append", required=True)
    w.add_argument("--post", action="store_true")
    w.set_defaults(fn=cmd_wp)
    s = sub.add_parser("summary")
    s.add_argument("--since", default=default_since(), help="closed on or after this date (default: 30 days ago)")
    s.set_defaults(fn=cmd_summary)
    args = ap.parse_args()
    if args.cmd == "wp":
        args.projects = args.projects or default_projects()
    args.fn(args)


if __name__ == "__main__":
    main()
