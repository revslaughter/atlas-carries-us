#!/usr/bin/env python3
"""The coach's experiment ledger (.claude/skills/qizzical/docs/process.md,
section 9.3): one entry per coach change, kept or retired when its time is up.

    experiments.py list [--file PATH]    every entry, with its Review by date and Decision
    experiments.py due [--file PATH] [--today YYYY-MM-DD]
                                         open entries whose Review by date has passed
    experiments.py check [--file PATH]   every entry has all lines and a valid date; exit 1 if not

The ledger is `.qizzical/experiments.md`. Each entry is a `## <exp id>` heading
and these lines (`- Name: value`): Change, Prediction, Measure, Baseline,
Decision rule, Kill criterion, Review by (YYYY-MM-DD), Decision. A Decision of
`open` (or empty) means the experiment still runs; `keep` or `retire` closes it.
Needs only python3, and works in a host repository.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date

FIELDS = ["Change", "Prediction", "Measure", "Baseline", "Decision rule",
          "Kill criterion", "Review by", "Decision"]
HEAD = re.compile(r"^##\s+(\S.*?)\s*$")
LINE = re.compile(r"^\s*(?:[-*]\s+)?(" + "|".join(FIELDS) + r")\s*:\s*(.*?)\s*$")
CLOSED = {"keep", "retire"}


def default_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    for base in (os.getcwd(), root):
        p = os.path.join(base, ".qizzical", "experiments.md")
        if os.path.exists(p):
            return p
    return os.path.join(os.getcwd(), ".qizzical", "experiments.md")


def parse(text: str) -> list[dict]:
    """[{"id", "fields": {name: value}}] in file order. Text before the first
    `## ` heading is the header and is ignored. The header's entry form is
    indented, so it is not an entry."""
    entries: list[dict] = []
    for raw in text.splitlines():
        m = HEAD.match(raw)
        if m:
            entries.append({"id": m.group(1), "fields": {}})
            continue
        m = LINE.match(raw)
        if m and entries:
            entries[-1]["fields"].setdefault(m.group(1), m.group(2))
    return entries


def parse_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None
    except ValueError:
        return None


def problems(entries: list[dict]) -> list[str]:
    out = []
    seen = set()
    for e in entries:
        f = e["fields"]
        if e["id"] in seen:
            out.append(f"{e['id']}: duplicate id")
        seen.add(e["id"])
        for name in FIELDS:
            if not f.get(name):
                out.append(f"{e['id']}: missing line '{name}'")
        if f.get("Review by") and parse_date(f["Review by"]) is None:
            out.append(f"{e['id']}: Review by '{f['Review by']}' is not a date (YYYY-MM-DD)")
        d = f.get("Decision", "").lower()
        if d and d != "open" and d.split()[0].rstrip(".:,") not in CLOSED:
            out.append(f"{e['id']}: Decision '{f['Decision']}' is not open, keep or retire")
    return out


def is_open(e: dict) -> bool:
    d = e["fields"].get("Decision", "").lower().split()
    return not d or d[0].rstrip(".:,") not in CLOSED


def due(entries: list[dict], today: date) -> list[dict]:
    out = []
    for e in entries:
        when = parse_date(e["fields"].get("Review by", ""))
        if is_open(e) and when is not None and when < today:
            out.append(e)
    return out


def line(e: dict) -> str:
    f = e["fields"]
    return f"{e['id']}  review by {f.get('Review by', '?')}  decision {f.get('Decision') or 'open'}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["list", "due", "check"])
    ap.add_argument("--file", default=None)
    ap.add_argument("--today", default=None, help="YYYY-MM-DD, default today")
    a = ap.parse_args(argv)
    path = a.file or default_path()
    try:
        with open(path, encoding="utf-8") as fh:
            entries = parse(fh.read())
    except FileNotFoundError:
        entries = []
    if a.cmd == "list":
        for e in entries:
            print(line(e))
        return 0
    if a.cmd == "due":
        today = parse_date(a.today) if a.today else date.today()
        if today is None:
            print("--today must be YYYY-MM-DD", file=sys.stderr)
            return 2
        for e in due(entries, today):
            print(line(e))
        return 0
    bad = problems(entries)
    for p in bad:
        print(p)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
