---
name: coach
description: Run the process coach on an orchestrator transcript. Writes a digest of the newest session transcript (or of a named file), starts the coach agent, and returns the link of its QI issue. Use when the developer runs /coach or asks how the last orchestrator run could improve.
---

# Coach runbook

The rules are in `docs/agentic/process.md`, section 9.3.

**Argument:** optional. A transcript file (`.jsonl`), and an optional start
time `YYYY-MM-DDTHH:MM` in UTC. Without a file, use the newest transcript of
this repository. Without a start, use the first time in the digest.

1. Write the digest into your scratchpad directory:
   `scripts/agentic/transcript-digest.py <file or --latest> > <scratchpad>/digest.md`.
   If the script finds no transcript, tell the developer in one line and
   stop. A cloud session keeps only its own transcripts: an orchestrator run
   of another session is not on this machine.
2. Read the "From" time in the head of the digest when no start was given.
   Write it as `YYYY-MM-DDTHH:MM`.
3. Start the `coach` agent in the foreground with the prompt
   `Coach the run since <start>. Digest: <path>.` Send nothing else.
4. Give the developer the coach's answer: the issue link, or "nothing to
   propose". Add nothing.
