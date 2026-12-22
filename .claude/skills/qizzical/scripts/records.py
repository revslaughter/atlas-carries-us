"""Read the records that a run leaves on GitHub: the review comments, the token
records, the closing lines and the times. Also the price of a token count.

One rule, one place: the scripts of this folder and the measurement package
(`qizzical/shared.py`) both read through this module. It has no network, no
settings and no import from this folder, so that both can load it.

Caller: ghlib, token-report, review-layers, orchestrate-next, and the qizzical package
Remove: never by date; when nothing imports it
"""
import argparse
import json
import re
from datetime import datetime

# ---- review comments -----------------------------------------------------

# L1, L2: the reviewer. D: the delegate, the developer's stand-in on a
# needs-human PR; only D may say `escalate`. A new layer or verdict goes here.
LAYERS = r"L[12]|D"
VERDICTS = r"approve|changes|escalate"

# The strict marker, for the merge gate: `contract=additive|breaking` is
# optional. Only the L2 reviewer sets it, on a PR that changes a merged
# contract (process section 6.3).
MARKER = re.compile(rf"\A\s*<!-- review:({LAYERS}) verdict=({VERDICTS})(?: contract=(additive|breaking))? -->")
ESCAPED = re.compile(rf"&lt;!--\s*review:(?:{LAYERS})\b")
# The lenient marker, for counts: a comment tool may have escaped it.
_ANY_MARKER = re.compile(rf"\A\s*(?:<|&lt;)!--\s*review:({LAYERS})\b([^\n]*?)(?:-->|--&gt;)")
_VERDICT = re.compile(rf"verdict=({VERDICTS})\b")
# `1. [blocking] text` or `1. [blocking:<category>] text`.
_FINDING = re.compile(r"^\s*(?:\d+\.|[-*])\s*\[(blocking|nit)(?::[a-z0-9-]+)?\]", re.I | re.M)
_ORCHESTRATOR = "Layer-2 review (orchestrator)"
_HEAD_SHA = re.compile(r"(?i)\bhead\b[^`\n]{0,20}?`?([0-9a-f]{7,40})\b")


def parse_review(body):
    """The facts of one review comment, or None when it is not one. `source`
    says who did an L2 review: "orchestrator" or "agent"."""
    m = _ANY_MARKER.match(body or "")
    if not m:
        return None
    kinds = [k.lower() for k in _FINDING.findall(body)]
    verdict, head = _VERDICT.search(m.group(2)), _HEAD_SHA.search(body)
    source = None
    if m.group(1) == "L2":
        source = "orchestrator" if _ORCHESTRATOR in body else "agent"
    return {"layer": m.group(1), "source": source, "blocking": kinds.count("blocking"), "nit": kinds.count("nit"),
            "escaped": body.lstrip().startswith("&lt;"), "verdict": verdict.group(1) if verdict else None,
            "head_sha": head.group(1) if head else None}


# ---- titles and closing lines --------------------------------------------

# An issue ID such as WP-109, FH-4, Auth-26t, or WP-06a.
ID = r"[A-Za-z]+-\d+[a-z]?"
TITLE_ID = re.compile(rf"\[({ID})\]")


def title_id(title):
    """The upper-cased [ID] at the start of a title, or None."""
    m = TITLE_ID.match(title or "")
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


# ---- token records and prices --------------------------------------------

TOKENS_MARKER = "<!-- tokens -->"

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


def parse_tokens(body):
    """The token record of a comment, or None. Bad JSON raises ValueError."""
    if not (body or "").startswith(TOKENS_MARKER):
        return None
    m = re.search(r"```json\n(.*?)\n```", body, re.S)
    return json.loads(m.group(1)) if m else None


def price_table(settings):
    """(prices, date): the `token_prices` setting when it is not empty, else
    DEFAULT_PRICES. A row with a missing or non-number price is an error."""
    custom = settings.get("token_prices") or {}
    if not custom:
        return DEFAULT_PRICES, DEFAULT_PRICES_DATE
    for fam, row in custom.items():
        if not isinstance(row, dict) or set(row) != {"in", "out", "cache_read"} or \
                not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in row.values()):
            raise SystemExit(f"token_prices.{fam}: give a number for each of in, out, and cache_read")
    return custom, settings.get("token_prices_date") or "an unknown date"


def family(model, prices):
    """The price family of a model name, or None. Takes the first of a list."""
    for part in (model or "").split(","):
        for fam in prices:
            if fam in part:
                return fam
    return None


def price_row(model, prices):
    """(row, known) of a model. A model that matches no family gets the
    dearest row, an upper bound, and known is False."""
    fam = family(model, prices)
    known = fam is not None
    if not known:
        fam = max(prices, key=lambda f: (prices[f]["out"], prices[f]["in"]))
    return prices[fam], known


def cost(tokens, row):
    """The dollars of a token total at the prices `row`. With no
    `cache_write_1h`, every cache write counts as a 5-minute write."""
    w1h = tokens.get("cache_write_1h") or 0
    w5 = max((tokens.get("cache_write") or 0) - w1h, 0)
    return ((tokens.get("in") or 0) * row["in"] + (tokens.get("out") or 0) * row["out"]
            + (tokens.get("cache_read") or 0) * row["cache_read"]
            + (w5 * WRITE_5M + w1h * WRITE_1H) * row["in"]) / 1e6


# ---- times ---------------------------------------------------------------

STAMP = "%Y-%m-%dT%H:%M:%SZ"


def utc_stamp(text):
    """`YYYY-MM-DDTHH:MM[:SS]Z` as GitHub writes it, so that stamps compare as text."""
    for f in (STAMP, "%Y-%m-%dT%H:%MZ"):
        try:
            return datetime.strptime(text, f).strftime(STAMP)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"{text!r} is not a UTC time such as 2026-12-21T09:30:00Z")
