#!/usr/bin/env python3
"""Claim work before an agent starts it, so `qizzical next` never starts it twice.

    qizzical claim start ISSUE                       set status:in-progress on a WP
    qizzical claim review PR                         a reviewer starts on the PR head
    qizzical claim fix PR [--relabel MODEL]          an implementer starts a fix round
    qizzical claim done PR                           the fix round ended with no commit:
                                                     the PR gets a new review
    qizzical claim decision PR                       the PR waits for the developer
    qizzical claim release REF [--relabel MODEL]     the agent stopped with no result:
                                                     free the work again
    qizzical decide PR fix|overrule --quote "..."    record the developer's answer
    qizzical remark PR --quote "..."                 record what the developer wants changed

`decide` posts the decision with the quote and drops `status:escalated` from
the WP. `fix` gives a fix round; `overrule` treats the review as approved
(merge gates 2 and 3) and adds `human-approved` (gate 4).

`remark` posts the developer's words on the PR. The next fix round does what
they ask. When no fix round is due, `next` starts one, also on an approved PR.

`orchestrate-next.py` prints the claim of each action that starts an agent.
Run the claim, then start the agent. A PR claim is one comment
`<!-- claim:KIND head=SHA -->` (ghlib.CLAIM). It ends by itself: a review
claim at the next verdict, a fix claim at the next push or at `claim done`,
any claim without a result after ghlib.CLAIM_HOURS (a decision waits for the
developer as long as it takes). `--relabel` also moves the WP (of the PR, or the issue itself)
to `model:MODEL` and logs `Decision: relabel.` on its issue (process 4.8):
use `release N --relabel sonnet` when a haiku implementer returns a model
escalation request.

Needs python3 and an authenticated `gh`.
"""
import argparse
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402

STATUSES = ("blocked", "ready", "in-progress", "in-review", "escalated")
MODELS = ("opus", "sonnet", "haiku")


def label_ops(have, want, family):
    """(labels to add, labels to remove) so that `want` is the one label of
    `family` (a prefix such as "status:")."""
    add = [] if want in have else [want]
    drop = [l for l in have if l.startswith(family) and l != want]
    return add, drop


def set_label(n, have, want, family):
    add, drop = label_ops(have, want, family)
    if add:
        ghlib.api(f"issues/{n}/labels", "POST", {"labels": add})
    for lab in drop:
        ghlib.api(f"issues/{n}/labels/{urllib.parse.quote(lab, safe='')}", "DELETE")


def labels_of(n):
    return [l["name"] for l in ghlib.api(f"issues/{n}")["labels"]]


def relabel_issue(i, model, why):
    have = labels_of(i)
    old = next((l for l in have if l.startswith("model:")), "none")
    set_label(i, have, f"model:{model}", "model:")
    ghlib.api(f"issues/{i}/comments", "POST", {"body": (
        f"Decision: relabel. {old} to model:{model}: {why} (process 4.8).")})
    print(f"#{i}: model:{model}")


def claim_pr(kind, n, result=None, relabel=None, quote=None, pr=None):
    pr = pr or ghlib.api(f"pulls/{n}")
    head = pr["head"]["sha"]
    ghlib.api(f"issues/{n}/comments", "POST", {"body": ghlib.claim_body(kind, head, result, quote)})
    print(f"claimed {kind} on PR #{n} at {head[:7]}" + (f", result {result}" if result else ""))
    if relabel:
        for i in ghlib.closing_lines(pr["body"]):
            relabel_issue(i, relabel, "the implementer could not finish on the cheaper model")
    return pr


def decide(n, result, quote):
    """Record the developer's answer to an escalated PR."""
    pr = claim_pr("decision", n, result, quote=quote)
    for i in ghlib.closing_lines(pr["body"]):
        have = labels_of(i)
        if "status:escalated" in have:
            set_label(i, have, "status:in-review", "status:")
            print(f"#{i}: status:in-review")
    if result == "overrule":
        ghlib.api(f"issues/{n}/labels", "POST", {"labels": ["human-approved"]})
        print(f"PR #{n}: human-approved")


def remark(n, quote):
    """Post a developer remark. 1 when `next` would not count the comment."""
    body = "<!-- remark -->\nDeveloper remark, recorded with `qizzical remark`, word for word:\n\n" + \
        "\n".join("> " + line for line in quote.strip().splitlines())
    c = ghlib.api(f"issues/{n}/comments", "POST", {"body": body})
    if not ghlib.is_remark(c):
        print(f"PR #{n}: the remark is posted, but `gh` is logged in as an account with no write "
              "access to the repo, so no fix round reads it", file=sys.stderr)
        return 1
    print(f"PR #{n}: remark recorded; the next fix round reads it")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=["start", "review", "fix", "done", "decision", "release", "decide", "remark"])
    ap.add_argument("ref", help="the issue (start) or PR number; '#' and 'PR' are allowed")
    ap.add_argument("result", nargs="?", choices=["fix", "overrule"],
                    help="for decide: the developer's answer")
    ap.add_argument("--quote", help="for decide and remark: the developer's words")
    ap.add_argument("--relabel", choices=MODELS)
    a = ap.parse_args(argv)
    n = int("".join(ch for ch in a.ref if ch.isdigit()))
    if a.kind == "decide" and not (a.result and a.quote and a.quote.strip()):
        ap.error("`decide PR fix|overrule --quote ...` needs both")
    if a.kind == "remark" and not (a.quote and a.quote.strip()):
        ap.error("`remark PR --quote ...` needs the quote")
    if a.kind != "decide" and (a.result or (a.quote and a.kind != "remark")):
        ap.error("only `decide` takes a result, and only `decide` and `remark` take --quote")
    if a.relabel and a.kind not in ("fix", "release"):
        ap.error("--relabel goes with `fix` or `release` only")
    if a.kind == "decide":
        decide(n, a.result, a.quote)
        return 0
    if a.kind == "remark":
        return remark(n, a.quote)
    if a.kind == "start":
        set_label(n, labels_of(n), "status:in-progress", "status:")
        print(f"#{n}: status:in-progress")
    elif a.kind == "release":
        pr = ghlib.api(f"pulls/{n}", missing_ok=True)
        if pr:
            claim_pr("release", n, relabel=a.relabel, pr=pr)
        else:
            set_label(n, labels_of(n), "status:ready", "status:")
            print(f"#{n}: status:ready")
            if a.relabel:
                relabel_issue(n, a.relabel, "the implementer returned a model escalation request")
    else:
        claim_pr(a.kind, n, relabel=a.relabel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
