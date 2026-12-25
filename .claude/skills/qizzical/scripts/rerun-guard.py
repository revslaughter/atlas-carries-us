#!/usr/bin/env python3
"""Re-run the CI job `protected-paths` of a PR when it failed before the last
scope grant on the issue that the PR closes.

    qizzical rerun-guard PR

The job reads the Owned files when it starts, so a later grant leaves it red.
`qizzical approve` does this itself. `qizzical next` prints `rerun-guard` for
the case that is left: the job still ran when the grant came.

It re-runs nothing else: a guard that failed after the grant is a real
failure. The exit code is 1 when GitHub refuses the re-run, else 0.

Needs python3 and an authenticated `gh`.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghlib  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(prog="qizzical rerun-guard", description=__doc__.split("\n\n")[0])
    ap.add_argument("pr", type=lambda s: int(s.lstrip("#")))
    n = ap.parse_args(argv).pr
    pr = ghlib.api(f"pulls/{n}")
    state, text = ghlib.rerun_stale_guard(pr["head"]["sha"], ghlib.closing_lines(pr.get("body")))
    print(f"PR #{n}: {text}")
    return 1 if state == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
