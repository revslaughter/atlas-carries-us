#!/usr/bin/env python3
"""Score a reviewer on past PR heads with a known defect.

    .claude/skills/qizzical/scripts/review-eval.py prompts --reviewer pr-reviewer [--cases FILE] [--json]
    .claude/skills/qizzical/scripts/review-eval.py score DIR [--cases FILE] [--json]

The cases are in .qizzical/review-eval-cases.json: each one is a PR head
that a blocking review once saw (kind `defect`, with the file and one to
three key words of the defect), or a merged head with no known later defect
(kind `clean`). A reviewer change gets a score before it merges
(.claude/skills/qizzical/docs/process.md section 9.4). The file ships with no cases: the
project collects its own (.claude/skills/qizzical/docs/review-eval.md, section 4).

`prompts` prints one prompt for each case, each under a header line
`=== <case id> (<reviewer>) ===`. The prompt is the eval line of the
reviewer files: `Eval: review <sha> against issue #<n>.`

A session runs the prompts like this:

1. Run `prompts --reviewer <agent>`, where <agent> is `pr-reviewer` (a file
   in .claude/agents/). Run its agents on opus to score the layer-2 depth.
2. For each case, start ONE FRESH agent of that type with the Agent tool,
   with `isolation: "worktree"`, and the prompt of the case as its whole
   prompt. Never reuse an agent for a second case: it would carry the
   first review in its context.
3. The agent posts nothing and returns the comment text. Write that text to
   `DIR/<case id>.md`. Run the cases in parallel, 6 at a time at most.
4. Run `score DIR`.

`score` reads `DIR/<case id>.md` for each case and prints, for each case,
`hit` or `miss`, and for each clean case `ok` or `false block`, then the
totals. A defect case is a hit when one blocking finding names the case's
file (its full path, with or without `:line`) and one of its key words (case does not
matter, and a key word matches whole words only). A clean case holds a false
block for each blocking finding of its comment. A defect case with no comment
file is a `miss`, marked `no comment`. A clean case with no comment file, or
whose comment lacks the `<!-- review:` marker, is `no review`: it stays out of
the clean totals. The score judges nothing else: a human reads the misses.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
from config import ROOT, STATE  # noqa: E402

CASES = os.path.join(STATE, "review-eval-cases.json")
AGENTS = config.AGENTS

FINDING = re.compile(r"^\s*(?:\d+\.|[-*])\s*\[(blocking|nit)(?::[a-z0-9-]+)?\]", re.I)
STOP = re.compile(r"^\s*(?:#{1,6}\s|---|L2 requested:|\*\*Verdict)")
MARKER = re.compile(r"(?:<|&lt;)!--\s*review:")


def check_case(c):
    """The problem of a case, or None. Other keys of the object (an example
    note, say) do no harm."""
    name = c.get("id") if isinstance(c, dict) else None
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        return f"case {name!r}: `id` is a name of letters, digits, `.`, `_`, and `-`"
    if c.get("kind") not in ("defect", "clean"):
        return f"case {name}: kind must be defect or clean"
    if not re.fullmatch(r"[0-9a-f]{40}", str(c.get("sha", ""))):
        return f"case {name}: `sha` is the full 40-character commit ID"
    for key in ("pr", "issue"):
        if not isinstance(c.get(key), int) or isinstance(c.get(key), bool):
            return f"case {name}: `{key}` is a number"
    if c["kind"] == "defect" and not (c.get("file") and 1 <= len(c.get("keywords", [])) <= 3):
        return f"case {name}: a defect case needs a file and one to three keywords"
    return None


def load_cases(path=CASES):
    """The cases of the file. A missing file, a bad case, or a repeated id
    is an error. A file with no cases gives []."""
    if not os.path.isfile(path):
        sys.exit(f"review-eval: no case file {path}")
    with open(path) as f:
        cases = json.load(f).get("cases") or []
    seen = set()
    for c in cases:
        problem = check_case(c)
        if problem:
            sys.exit(f"review-eval: {problem}")
        if c["id"] in seen:
            sys.exit(f"review-eval: duplicate case id {c['id']}")
        seen.add(c["id"])
    return cases


def need_cases(cases, path):
    if not cases:
        sys.exit(f"review-eval: no cases in {path}. Collect them from your own blocked reviews "
                 f"(.claude/skills/qizzical/docs/review-eval.md, section 4).")


def prompt_of(case):
    return f"Eval: review {case['sha']} against issue #{case['issue']}."


def blocking_findings(text):
    """The text of each `[blocking]` or `[blocking:<category>]` finding of a review comment. A finding
    runs on over the lines that follow, until a blank line, a heading, or the
    next finding."""
    out, cur = [], None
    for line in (text or "").splitlines():
        m = FINDING.match(line)
        if m:
            if cur is not None:
                out.append(" ".join(cur))
            cur = [line.strip()] if m.group(1).lower() == "blocking" else None
        elif cur is not None and line.strip() and not STOP.match(line):
            cur.append(line.strip())
        elif cur is not None:
            out.append(" ".join(cur))
            cur = None
    if cur is not None:
        out.append(" ".join(cur))
    return out


def is_hit(case, findings):
    """True when one finding names the case's full file path (a longer path
    that ends in it does not count) and one of its key words as whole words."""
    path = re.escape((case.get("file") or "").lower())
    where = re.compile(r"(?<![\w./-])" + path + r"(?![\w/-]|\.\w)")
    words = [re.compile(r"(?<!\w)" + re.escape(k.lower()) + r"(?!\w)") for k in case["keywords"]]
    for f in findings:
        low = f.lower()
        if where.search(low) and any(w.search(low) for w in words):
            return True
    return False


def score_case(case, text):
    """One result: {"id", "kind", "result", "blocking", "comment"}. `result` is
    hit or miss for a defect case, ok or false block for a clean case."""
    findings = blocking_findings(text)
    if case["kind"] == "clean" and not (text and MARKER.search(text)):
        result = "no review"
    elif case["kind"] == "defect":
        result = "hit" if is_hit(case, findings) else "miss"
    else:
        result = "false block" if findings else "ok"
    return {"id": case["id"], "kind": case["kind"], "result": result,
            "blocking": len(findings), "comment": text is not None}


def read_comment(directory, case_id):
    for ext in (".md", ".txt"):
        p = os.path.join(directory, case_id + ext)
        if os.path.isfile(p):
            with open(p) as f:
                return f.read()
    return None


def totals(results):
    d = [r for r in results if r["kind"] == "defect"]
    c = [r for r in results if r["kind"] == "clean" and r["result"] != "no review"]
    return {"defect_cases": len(d), "hits": sum(r["result"] == "hit" for r in d),
            "clean_cases": len(c), "clean_with_false_block": sum(r["result"] == "false block" for r in c),
            "false_blocks": sum(r["blocking"] for r in c),
            "clean_no_review": sum(r["result"] == "no review" for r in results), "missing_comments": sum(not r["comment"] for r in results)}


def render(cases, results):
    by_id = {c["id"]: c for c in cases}
    lines = []
    for r in results:
        c = by_id[r["id"]]
        tag = "" if r["comment"] else "  (no comment)"
        extra = f"  [{r['blocking']} blocking]" if r["kind"] == "clean" and r["blocking"] else ""
        lines.append(f"{r['id']:<14} {r['result']:<12} PR #{c['pr']}  {c['defect']}{extra}{tag}")
    t = totals(results)
    lines.append("")
    lines.append(f"defects: {t['hits']}/{t['defect_cases']} hit")
    lines.append(f"clean:   {t['clean_with_false_block']}/{t['clean_cases']} cases with a false block "
                 f"({t['false_blocks']} false blocking findings)")
    if t["clean_no_review"]:
        lines.append(f"clean cases with no review (left out): {t['clean_no_review']}")
    if t["missing_comments"]:
        lines.append(f"missing comments: {t['missing_comments']}")
    return "\n".join(lines)


def cmd_prompts(a):
    if not re.fullmatch(r"[a-z0-9-]+", a.reviewer) or not os.path.isfile(os.path.join(AGENTS, a.reviewer + ".md")):
        sys.exit(f"--reviewer must name a file in .claude/agents/ (e.g. pr-reviewer): {a.reviewer}")
    cases = load_cases(a.cases)
    need_cases(cases, a.cases)
    if a.json:
        print(json.dumps([{"id": c["id"], "reviewer": a.reviewer, "prompt": prompt_of(c)} for c in cases], indent=2))
        return
    for c in cases:
        print(f"=== {c['id']} ({a.reviewer}) ===")
        print(prompt_of(c))


def cmd_score(a):
    if not os.path.isdir(a.dir):
        sys.exit(f"not a folder: {a.dir}")
    cases = load_cases(a.cases)
    need_cases(cases, a.cases)
    results = [score_case(c, read_comment(a.dir, c["id"])) for c in cases]
    if a.json:
        print(json.dumps({"results": results, "totals": totals(results)}, indent=2))
    else:
        print(render(cases, results))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prompts", help="print one prompt for each case")
    p.add_argument("--reviewer", required=True, help="an agent in .claude/agents/")
    p.add_argument("--cases", default=CASES)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_prompts)
    s = sub.add_parser("score", help="score the comments in DIR")
    s.add_argument("dir")
    s.add_argument("--cases", default=CASES)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_score)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
