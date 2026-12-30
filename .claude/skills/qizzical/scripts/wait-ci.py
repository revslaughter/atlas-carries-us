#!/usr/bin/env python3
"""Wait for the CI of a PR to end, then print its state.

    qizzical wait PR [--timeout MINUTES]

It reads the PR head and its check runs every 30 seconds until no run is
pending, prints one line and exits 0:

    head <sha12> ci <state>

`<state>` is the state of `ghlib.ci_of`: green, red, base-red, stale-guard,
out-of-minutes or none. The exit code says that the wait ended, not that CI
passed: read the state.

`none` (no check run, or only skipped ones) can mean that CI has not started,
so it is printed only after it holds for 5 minutes on the same head. A failed
`gh` call is retried: it never counts as a state.

When the time ends it prints `head <sha12> ci timeout` (`head unknown` when
the head was never read), the reason on stderr, and exits 1. The default
timeout is 25 minutes, which is less than the 30 minutes that a background
command gets by default.

Caller: the orchestrator, in a background command (reference/run.md).
Remove: when the session gets a wake from GitHub when the CI of a PR ends.

Needs python3 and an authenticated `gh`.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402

TIMEOUT_MINUTES = 25
POLL_SECONDS = 30
NONE_SECONDS = 300  # how long `none` must hold before it is the answer


def read(n):
    """(head, state, detail) of PR `n` now. A failed `gh` call raises SystemExit."""
    pr = ghlib.api(f"pulls/{n}")
    head = pr["head"]["sha"]
    return (head, *ghlib.ci_of(head, pr["base"]["ref"], ghlib.closing_lines(pr.get("body"))))


def wait(n, seconds):
    """(head or None, state or "timeout", detail)."""
    deadline = time.monotonic() + seconds
    head, last = None, "no answer from gh"
    none_head, none_since = None, 0.0
    while True:
        try:
            head, state, detail = read(n)
        except (SystemExit, OSError, ValueError, KeyError, TypeError) as e:
            last = str(e)
        else:
            last = detail
            if state != "none":
                none_head = None
                if state != "pending":
                    return head, state, detail
            elif head != none_head:
                none_head, none_since = head, time.monotonic()
            elif time.monotonic() - none_since >= NONE_SECONDS:
                return head, state, detail
        left = deadline - time.monotonic()
        if left <= 0:
            return head, "timeout", last
        time.sleep(min(POLL_SECONDS, left))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qizzical wait", description=__doc__.split("\n\n")[0])
    ap.add_argument("pr", type=lambda s: int(s.lstrip("#")))
    ap.add_argument("--timeout", type=float, default=TIMEOUT_MINUTES, metavar="MINUTES")
    args = ap.parse_args(argv)
    head, state, detail = wait(args.pr, args.timeout * 60)
    print(f"head {head[:12] if head else 'unknown'} ci {state}")
    if state == "timeout":
        print(f"qizzical wait: PR #{args.pr}, {args.timeout:g} minutes: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
