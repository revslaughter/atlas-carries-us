#!/usr/bin/env python3
"""Condense a Claude Code session transcript for the coach
(.claude/skills/qizzical/docs/process.md, section 9.3).

    .claude/skills/qizzical/scripts/transcript-digest.py [FILE.jsonl | --latest] [--max-chars N]

A transcript is the JSON-lines file of one session, in
~/.claude/projects/<folder>/<session>.jsonl. <folder> is the session's start
folder, with "-" for each character that is not a letter or a digit.
--latest takes the newest transcript of the folder of the git root (or of
the current folder, when no transcript is there). The files of the session's subagents, in <session>/subagents/, add
one line each to the statistics.

The digest has five parts, in this order:

    1. the session: id, first and last time, models
    2. statistics: tool calls by tool, failed calls, repeated commands,
       long gaps
    3. each message of the developer, in full up to 1500 characters
    4. the timeline: one line for each tool call, with its result when it
       failed, and each text the session wrote to the developer
    5. the subagents: one line each, and under it each failed tool call of
       that subagent: the tool name, its command or target, and the first
       120 characters of the error. These lines
       take at most a quarter of --max-chars; the rest become one cut line

It keeps the first three parts whole. It cuts the middle of the timeline
when the digest exceeds --max-chars (default 60000). It judges nothing.
No network.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import subprocess
import sys

GAP_MINUTES = 10
REPEAT = 3


def read(path):
    """The records of a transcript file. A line that is not JSON is skipped."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def text_of(content):
    """The plain text of a message content: a string, or the text blocks of
    a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def short(value, n):
    """`value` on one line, cut to `n` characters."""
    s = " ".join(str(value).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def tool_summary(name, inp):
    """One short description of a tool call."""
    inp = inp or {}
    for key in ("command", "description", "file_path", "pattern", "prompt", "query", "skill"):
        if key in inp:
            return short(inp[key], 160)
    return short(json.dumps(inp, sort_keys=True), 160)


def is_developer(rec):
    """True for a message that the developer typed: a user record whose
    content is text, not a tool result, and not a meta or system insert."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isSidechain"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return False
    text = text_of(content).strip()
    return bool(text) and not text.startswith(("<command-", "<local-command", "<system-reminder>"))


def stamp(rec):
    return rec.get("timestamp") or ""


def parse_time(s):
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def digest(records, max_chars=60000, subagents=()):
    """The digest text of one transcript. `subagents` holds (name, records)."""
    calls, results, developer, said, models = [], {}, [], [], set()
    for rec in records:
        msg = rec.get("message") or {}
        if rec.get("type") == "assistant" and not rec.get("isSidechain"):
            if msg.get("model"):
                models.add(msg["model"])
            for b in msg.get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    calls.append({"id": b.get("id"), "at": stamp(rec), "name": b.get("name", "?"),
                                  "what": tool_summary(b.get("name"), b.get("input"))})
                elif b.get("type") == "text" and b.get("text", "").strip():
                    said.append({"at": stamp(rec), "text": b["text"]})
        elif rec.get("type") == "user":
            content = msg.get("content")
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        body = b.get("content")
                        results[b.get("tool_use_id")] = {
                            "error": bool(b.get("is_error")),
                            "text": text_of(body) if not isinstance(body, str) else body}
            if is_developer(rec):
                developer.append({"at": stamp(rec), "text": text_of(content)})

    times = [t for t in (parse_time(stamp(r)) for r in records if stamp(r)) if t]
    session = next((r.get("sessionId") for r in records if r.get("sessionId")), "?")
    head = ["# Transcript digest", "",
            f"- Session: {session}",
            f"- From {min(times).isoformat() if times else '?'} to {max(times).isoformat() if times else '?'}",
            f"- Models: {', '.join(sorted(models)) or '?'}", ""]

    failed = [c for c in calls if results.get(c["id"], {}).get("error")]
    by_tool = collections.Counter(c["name"] for c in calls)
    repeats = [(w, n) for w, n in collections.Counter(
        (c["name"], c["what"]) for c in calls).items() if n >= REPEAT]
    gaps = []
    stamps = sorted(t for t in (parse_time(c["at"]) for c in calls) if t)
    for a, b in zip(stamps, stamps[1:]):
        if (b - a).total_seconds() >= GAP_MINUTES * 60:
            gaps.append(f"{a.isoformat()} to {b.isoformat()} ({int((b - a).total_seconds() // 60)} min)")
    stats = ["## Statistics", "",
             f"- Tool calls: {len(calls)} ("
             + ", ".join(f"{k} {v}" for k, v in by_tool.most_common()) + ")",
             f"- Failed tool calls: {len(failed)}",
             f"- Messages from the developer: {len(developer)}"]
    for (name, what), n in sorted(repeats, key=lambda x: -x[1]):
        stats.append(f"- Repeated {n} times: {name}: {what}")
    for g in gaps:
        stats.append(f"- Gap of {GAP_MINUTES} min or more between tool calls: {g}")
    stats.append("")

    dev = ["## Messages from the developer", ""]
    for d in developer:
        dev.append(f"- {d['at']}: {short(d['text'], 1500)}")
    dev.append("")

    events = [(c["at"], "call", c) for c in calls] + [(s["at"], "said", s) for s in said]
    timeline = []
    for at, kind, e in sorted(events, key=lambda x: x[0]):
        if kind == "call":
            r = results.get(e["id"], {})
            line = f"- {at[11:19]} {e['name']}: {e['what']}"
            if r.get("error"):
                line += f"\n  FAILED: {short(r.get('text', ''), 300)}"
            timeline.append(line)
        else:
            timeline.append(f"- {at[11:19]} SAID: {short(e['text'], 300)}")

    subs = []
    if subagents:
        subs = ["## Subagents", ""]
        budget, cut = max_chars // 4, 0
        for name, recs in subagents:
            n_calls = sum(1 for r in recs if r.get("type") == "assistant"
                          for b in (r.get("message") or {}).get("content") or []
                          if isinstance(b, dict) and b.get("type") == "tool_use")
            n_fail = sum(1 for r in recs if r.get("type") == "user"
                         for b in ((r.get("message") or {}).get("content") or [])
                         if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"))
            subs.append(f"- {name}: {n_calls} tool calls, {n_fail} failed")
            uses, errs = {}, {}
            for r in recs:
                content = (r.get("message") or {}).get("content")
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        uses[b.get("id")] = (b.get("name", "?"), tool_summary(b.get("name"), b.get("input")))
                    elif b.get("type") == "tool_result" and b.get("is_error"):
                        errs[b.get("tool_use_id")] = text_of(b.get("content"))
            for i, err in errs.items():
                tool, what = uses.get(i, ("?", "?"))
                line = f"  - FAILED {tool}: {what}: {short(err, 120)}"
                if cut or len(line) + 1 > budget:
                    cut += 1
                else:
                    budget -= len(line) + 1
                    subs.append(line)
        if cut:
            subs.append(f"- … {cut} failed calls cut")
        subs.append("")

    fixed = "\n".join(head + stats + dev) + "\n## Timeline\n\n"
    tail = ("\n" + "\n".join(subs)) if subs else ""
    room = max_chars - len(fixed) - len(tail)
    body = "\n".join(timeline)
    if len(body) > room > 0:
        half = room // 2
        cut = len(body) - 2 * half
        body = body[:half] + f"\n- … {cut} characters of the timeline cut …\n" + body[-half:]
    return fixed + body + "\n" + tail


def project_folder(path):
    """The ~/.claude/projects folder name of a start folder."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def projects_dir(home=None, cwd=None):
    """The ~/.claude/projects folder that holds the transcripts of the
    session started at `cwd`: the folder of the git root when it holds
    transcripts, else the folder of `cwd`. The folder may not exist."""
    home = home or os.path.expanduser("~")
    cwd = cwd or os.getcwd()
    roots = []
    try:
        roots.append(subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                                    capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        pass
    roots.append(cwd)
    for root in roots:
        folder = os.path.join(home, ".claude", "projects", project_folder(root))
        if glob.glob(os.path.join(folder, "*.jsonl")):
            return folder
    return os.path.join(home, ".claude", "projects", project_folder(cwd))


def latest(home=None, cwd=None):
    """The newest transcript of the git root, or of the current folder."""
    files = glob.glob(os.path.join(projects_dir(home, cwd), "*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--latest", action="store_true")
    ap.add_argument("--max-chars", type=int, default=60000)
    args = ap.parse_args()
    path = args.file or (latest() if args.latest else None)
    if not path:
        sys.exit("give a transcript file, or --latest")
    if not os.path.exists(path):
        sys.exit(f"{path}: no such file")
    subs = []
    for f in sorted(glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "*.jsonl"))):
        subs.append((os.path.basename(f)[:-len(".jsonl")], read(f)))
    print(f"Transcript: {path}\n")
    print(digest(read(path), args.max_chars, subs))


if __name__ == "__main__":
    main()
