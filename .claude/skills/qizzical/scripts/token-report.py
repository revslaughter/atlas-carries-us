#!/usr/bin/env python3
"""Tokens per merged WP, from the Claude Code transcripts on this machine.

    .claude/skills/qizzical/scripts/token-report.py wp --issue N --pr M [--pr M2] [--post]
    .claude/skills/qizzical/scripts/token-report.py summary [--since YYYY-MM-DD]
    .claude/skills/qizzical/scripts/token-report.py writes PATH [PATH ...] [--json]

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

`writes` shows what the cache writes of transcripts hold
(.claude/skills/qizzical/docs/tokens.md, section 6). It reads the files you name and needs no network.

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
from the table DEFAULT_PRICES below.
"""
import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402
import scrum  # noqa: E402
from config import SETTINGS  # noqa: E402

MARKER = "<!-- tokens -->"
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


# Dollars per million tokens: input, output, cache read. A 5-minute cache
# write costs 1.25 times the input price, a 1-hour write 2 times. THESE ARE
# THE PRICES OF ONE DATE. Check https://www.anthropic.com/pricing, and set the
# `token_prices` and `token_prices_date` keys of .qizzical/agentic.json (they
# replace this table) when the date is old, or for models that this table
# lacks. A key is a family name: a model name that holds it uses its row.
DEFAULT_PRICES_DATE = "2026-11-16"
DEFAULT_PRICES = {"opus": {"in": 5.0, "out": 25.0, "cache_read": 0.50},
                  "sonnet": {"in": 3.0, "out": 15.0, "cache_read": 0.30},
                  "haiku": {"in": 1.0, "out": 5.0, "cache_read": 0.10}}
WRITE_5M, WRITE_1H = 1.25, 2.0


def price_table(settings=None):
    """(prices, date): the `token_prices` setting when it is not empty, else
    DEFAULT_PRICES. A row with a missing or non-number price is an error."""
    s = SETTINGS if settings is None else settings
    custom = s.get("token_prices") or {}
    if not custom:
        return DEFAULT_PRICES, DEFAULT_PRICES_DATE
    for fam, row in custom.items():
        if not isinstance(row, dict) or set(row) != {"in", "out", "cache_read"} or \
                not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in row.values()):
            raise SystemExit(f"token_prices.{fam}: give a number for each of in, out, and cache_read")
    return custom, s.get("token_prices_date") or "an unknown date"


PRICES, PRICES_DATE = price_table()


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


def family(model, prices=None):
    """The price family of a model name, or None. Takes the first of a list."""
    prices = prices or PRICES
    for part in (model or "").split(","):
        for fam in prices:
            if fam in part:
                return fam
    return None


def price_row(model, prices=None):
    """(row, known) of a model. A model that matches no family gets the
    dearest row, an upper bound, and known is False."""
    prices = prices or PRICES
    fam = family(model, prices)
    known = fam is not None
    if not known:
        fam = max(prices, key=lambda f: (prices[f]["out"], prices[f]["in"]))
    return prices[fam], known


def dollars(t, model, prices=None):
    """(cost, note) of a token total. note is "" or a mark for the row:
    `old` (no cache_write_1h: every write priced at 1.25 times) and `?`
    (unknown model: the dearest price, an upper bound)."""
    marks = []
    p, known = price_row(model, prices)
    if not known:
        marks.append("?")
    w1h = t.get("cache_write_1h")
    if w1h is None:
        w1h = 0
        marks.append("old")
    w5 = max(t["cache_write"] - w1h, 0)
    cost = (t["in"] * p["in"] + t["out"] * p["out"] + t["cache_read"] * p["cache_read"]
            + (w5 * WRITE_5M + w1h * WRITE_1H) * p["in"]) / 1e6
    return cost, ",".join(marks)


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


def wp_total(rec):
    """The four token kinds of one WP: its agents and its orchestrator share."""
    t = {k: rec["orchestrator"][k] for k in SHORT.values()}
    for a in rec["agents"]:
        for k in SHORT.values():
            t[k] += a[k]
    return t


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


def parse_comment(body):
    m = re.search(r"```json\n(.*?)\n```", body or "", re.S)
    return json.loads(m.group(1)) if body and body.startswith(MARKER) and m else None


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

# ---- writes: where the cache-write tokens of a transcript came from ----

MISS_MIN_CONTEXT = 20000
# A normal response reads its whole previous context; allow this much slack.
MISS_SLACK = 2048
SOURCE_ORDER = ("start", "compaction", "cache-miss")
SYNTHETIC = "<synthetic>"


def tool_group(name):
    """Tools of one MCP server count together: mcp__github__x -> mcp__github__*."""
    parts = (name or "").split("__")
    if parts[0] == "mcp" and len(parts) >= 3:
        return "__".join(parts[:2]) + "__*"
    return name or "unknown-tool"


def parse_ts(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


IMAGE_CHARS = 6000  # about 1,500 tokens at 4 characters; the base64 data says nothing of it


def result_chars(content):
    if isinstance(content, str):
        return len(content)
    n = 0
    for b in content or []:
        if isinstance(b, dict):
            if b.get("type") == "text":
                n += len(b.get("text") or "")
            elif b.get("type") == "image":
                n += IMAGE_CHARS
            else:
                n += len(json.dumps(b))
    return n


def write_events(path):
    """One record per API response, in order, each with what entered the
    context before it: {"id", "model", "usage", "ts", "wait", "compact",
    "out_chars", "entered": [(label, chars, tool_input)]}. A response on
    several lines counts one time."""
    recs, by_id, tools = [], {}, {}
    pending, compact = [], False
    with open(path) as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            ts = parse_ts(d.get("timestamp")) if d.get("timestamp") else None
            kind = d.get("type")
            if kind == "assistant":
                m = d.get("message", {})
                if m.get("model") == SYNTHETIC:
                    continue
                key = m.get("id") or d.get("requestId") or d.get("uuid")
                rec = by_id.get(key)
                if rec is None:
                    rec = {"id": key, "model": m.get("model"), "usage": {}, "ts": ts,
                           "end_ts": ts, "compact": compact, "out_chars": 0,
                           "entered": pending}
                    pending, compact = [], False
                    by_id[key] = rec
                    recs.append(rec)
                rec["usage"] = m.get("usage") or rec["usage"]
                if ts is not None:
                    rec["end_ts"] = ts
                for b in m.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        inp = json.dumps(b.get("input"))
                        rec["out_chars"] += len(inp)
                        tools[b.get("id")] = (tool_group(b.get("name")), inp)
                    elif b.get("type") == "text":
                        rec["out_chars"] += len(b.get("text") or "")
                    elif b.get("type") == "thinking":
                        rec["out_chars"] += len(b.get("thinking") or "")
            elif kind == "user":
                c = d.get("message", {}).get("content")
                if isinstance(c, str):
                    pending.append(("user", len(c), ""))
                for b in c if isinstance(c, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_result":
                        name, inp = tools.get(b.get("tool_use_id"), ("unknown-tool", ""))
                        pending.append((name, result_chars(b.get("content")), inp))
                    elif b.get("type") == "text":
                        pending.append(("user", len(b.get("text") or ""), ""))
            elif kind == "attachment":
                a = d.get("attachment")
                if isinstance(a, dict) and a.get("type") == "queued_command":
                    # A task notification (for example a background agent result).
                    p = a.get("prompt")
                    pending.append(("user", result_chars(p) if p else 0, ""))
            elif kind == "system" and d.get("subtype") == "compact_boundary":
                compact = True
    return real_responses(recs)


def zero_usage(usage):
    """True when no usage field holds a number above 0: an error or synthetic
    response, with no API call behind it."""
    return not any(isinstance(v, (int, float)) and v for v in usage.values())


def real_responses(recs):
    """Drop the responses with all-zero usage. Their compaction flag and the
    content that entered before them pass to the next real response, and the
    wait of each real response counts from the end of the real one before it."""
    out, carry, compact, last_end = [], [], False, None
    for r in recs:
        if zero_usage(r["usage"]):
            carry += r["entered"]
            compact = compact or r["compact"]
            continue
        r["entered"] = carry + r["entered"]
        r["compact"] = r["compact"] or compact
        r["wait"] = (r["ts"] - last_end
                     if r["ts"] is not None and last_end is not None else None)
        carry, compact = [], False
        last_end = r.pop("end_ts") or last_end
        out.append(r)
    return out


def write_cost(usage, model):
    """Dollars of the cache write of one response, each write at its lifetime."""
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    cc = usage.get("cache_creation") or {}
    w1h = min(int(cc.get("ephemeral_1h_input_tokens") or 0), cw)
    price = price_row(model)[0]["in"]
    return ((cw - w1h) * WRITE_5M + w1h * WRITE_1H) * price / 1e6


def analyze_writes(path):
    """Split the cache writes of one transcript by source. Returns
    {"sources": {name: {"tokens", "dollars"}}, "misses": {"count", "waits",
    "model_changes"}, "writes": [{"tokens", "source", "input"}]}."""
    sources, writes = {}, []
    base = os.path.basename(path)
    misses = {"count": 0, "waits": [], "model_changes": 0}

    def add(name, tokens, dollars, inp=""):
        s = sources.setdefault(name, {"tokens": 0.0, "dollars": 0.0})
        s["tokens"] += tokens
        s["dollars"] += dollars
        return {"tokens": tokens, "source": name, "input": inp[:80], "path": base}

    prev = None
    for r in write_events(path):
        u = r["usage"]
        if zero_usage(u):
            continue  # write_events drops these; kept as a guard
        cw = int(u.get("cache_creation_input_tokens") or 0)
        cr = int(u.get("cache_read_input_tokens") or 0)
        cost = write_cost(u, r["model"])
        if prev is None:
            writes.append(add("start", cw, cost))
        elif r["compact"]:
            writes.append(add("compaction", cw, cost))
        elif prev["ctx"] > MISS_MIN_CONTEXT and cr < prev["ctx"] - MISS_SLACK:
            misses["count"] += 1
            if r["wait"] is not None:
                misses["waits"].append(r["wait"])
            if r["model"] != prev["model"]:
                misses["model_changes"] += 1
            writes.append(add("cache-miss", cw, cost))
        elif cw:
            items = [("assistant output", prev["out_chars"], "")] + r["entered"]
            items = [i for i in items if i[1] > 0]
            size = sum(i[1] for i in items)
            if not items:
                writes.append(add("other", cw, cost))
            else:
                parts = {}
                for label, n, inp in items:
                    part = cw * n / size
                    add(label, part, cost * n / size)
                    old = parts.get(label)
                    if old is None:
                        parts[label] = (part, inp)
                    else:
                        parts[label] = (old[0] + part, old[1] if old[1] else inp)
                label, (_, inp) = max(parts.items(), key=lambda kv: kv[1][0])
                writes.append({"tokens": cw, "source": label, "input": inp[:80], "path": base})
        prev = {"ctx": cr + cw, "model": r["model"], "out_chars": r["out_chars"]}
    return {"sources": sources, "misses": misses,
            "writes": sorted(writes, key=lambda w: -w["tokens"])[:5]}


def merge_writes(results):
    out = {"sources": {}, "misses": {"count": 0, "waits": [], "model_changes": 0}, "writes": []}
    for r in results:
        for name, s in r["sources"].items():
            o = out["sources"].setdefault(name, {"tokens": 0.0, "dollars": 0.0})
            o["tokens"] += s["tokens"]
            o["dollars"] += s["dollars"]
        out["misses"]["count"] += r["misses"]["count"]
        out["misses"]["waits"] += r["misses"]["waits"]
        out["misses"]["model_changes"] += r["misses"]["model_changes"]
        out["writes"] += r["writes"]
    out["writes"] = sorted(out["writes"], key=lambda w: -w["tokens"])[:5]
    return out


def writes_view(res):
    """The JSON form of a result: rows by tokens, share, and dollars."""
    total = sum(s["tokens"] for s in res["sources"].values())
    order = sorted(res["sources"].items(),
                   key=lambda kv: (SOURCE_ORDER.index(kv[0]) if kv[0] in SOURCE_ORDER
                                   else len(SOURCE_ORDER), -kv[1]["tokens"]))
    w = res["misses"]["waits"]
    return {"total_tokens": round(total),
            "total_dollars": round(sum(s["dollars"] for s in res["sources"].values()), 4),
            "sources": [{"source": n, "tokens": round(s["tokens"]),
                         "share": round(s["tokens"] / total, 4) if total else 0.0,
                         "dollars": round(s["dollars"], 4)} for n, s in order],
            "cache_miss": {"count": res["misses"]["count"],
                           "median_wait_s": round(statistics.median(w), 1) if w else None,
                           "model_changes": res["misses"]["model_changes"]},
            "largest_writes": [{"tokens": round(x["tokens"]), "source": x["source"],
                                "input": x["input"], "path": x.get("path", "")}
                               for x in res["writes"]]}


def print_writes(title, view, show_path=False):
    print(f"\n{title}: {view['total_tokens']:,} tokens written, ${view['total_dollars']:,.2f}")
    print(f"  {'source':<28}{'tokens':>12}{'share':>8}{'dollars':>10}")
    for r in view["sources"]:
        print(f"  {r['source']:<28}{r['tokens']:>12,}{r['share']:>8.1%}{r['dollars']:>10.2f}")
    m = view["cache_miss"]
    if m["count"]:
        wait = "?" if m["median_wait_s"] is None else f"{m['median_wait_s']:.0f}s"
        print(f"  cache-miss: {m['count']} misses, median wait {wait}, "
              f"{m['model_changes']} after a change of model")
    if view["largest_writes"]:
        print("  largest writes:")
        for x in view["largest_writes"]:
            where = f"  [{x['path']}]" if show_path and x["path"] else ""
            print(f"    {x['tokens']:>10,}  {x['source']:<24}{x['input']}{where}")


def cmd_writes(args):
    results = []
    for path in args.paths:
        if not os.path.isfile(path):
            sys.exit(f"token-report: no such file: {path}")
        results.append((path, analyze_writes(path)))
    views = [(p, writes_view(r)) for p, r in results]
    total = writes_view(merge_writes([r for _, r in results])) if len(results) > 1 else None
    if args.json:
        print(json.dumps({"transcripts": [dict(v, path=p) for p, v in views], "totals": total},
                         indent=2))
        return
    print(f"Prices of {PRICES_DATE}; each write priced by its lifetime. "
          f"A split of tokens is an estimate by characters.")
    for p, v in views:
        print_writes(p, v)
    if total:
        print_writes(f"TOTALS over {len(views)} transcripts", total, show_path=True)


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
    x = sub.add_parser("writes")
    x.add_argument("paths", nargs="+")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_writes)
    args = ap.parse_args()
    if args.cmd == "wp":
        args.projects = args.projects or default_projects()
    args.fn(args)


if __name__ == "__main__":
    main()
