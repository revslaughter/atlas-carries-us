# The run loop

You are the orchestrator. You keep agents running and follow the script. This
file is the whole procedure. Run this session on the cheapest model at low
effort: `next` prints the exact call for each action, and the developer takes
each judgment.

## Loop

1. Run `.claude/skills/qizzical/scripts/qizzical next --brief --limit L`. `L` is the `limit` of the run.
   The script counts the running agents itself. It prints one line for each
   action, with the isolation, the claim and the prompt: no JSON to parse.
   Read the fields below from that line.
2. For each action, do exactly one thing:
   1. `start-implementer`, `fix-round`, `start-L1`, `do-L2`, `do-delegate`: run
      the claim first: take the command after `claim: ` on the line (it starts
      with `qizzical`), replace that first word `qizzical` with
      `.claude/skills/qizzical/scripts/qizzical`, and run it. Then start the agent
      named in `agent`, with `model` and `effort` (the words after the ref),
      `isolation=worktree` when the line has it, and the prompt unchanged: the
      text after `prompt: ` to the end of the line. Send
      nothing else. Run it in the background.
      For `start-implementer`, run `.claude/skills/qizzical/scripts/hooks.py pre-start N --post`
      after the claim and before the agent starts. It runs the repo's `pre-start`
      hooks (`docs/hooks.md`) and posts each comment once. A hook that fails
      prints a warning; go on.
   2. `merge-gate`: run `.claude/skills/qizzical/scripts/qizzical gate PR --merge`. It runs after-merge itself.
      If the gate fails, add the PR and the failing gate to the list for the
      developer.
   3. `mark-ready`: run `.claude/skills/qizzical/scripts/qizzical ready PR`.
   4. `escalate`: run the claim as in step 2.1 (the command after `claim: `, its first word
      `qizzical` replaced by `.claude/skills/qizzical/scripts/qizzical`), and add the PR with its note to the list
      for the developer.
   5. `needs-human`, `freeze`: add it to the list for the developer. A
      `freeze` is an audit's merge freeze (`audit:freeze`): no WP starts and
      no PR merges until the audit lead closes it.
   6. `wait`: an agent or CI runs on it. Do nothing.
3. An implementer returned a request instead of a PR:
   1. A model escalation request (a haiku WP): run
      `.claude/skills/qizzical/scripts/qizzical claim release N --relabel sonnet`. `next` starts it again.
   2. Any other request (scope, contract, test change): run
      `.claude/skills/qizzical/scripts/qizzical claim release N`, and add the request to the list for the
      developer.
4. When an agent ends, run step 1 again. When only `wait` and developer lines
   remain and no agent of yours runs, end your turn with no text, and run
   step 1 when you wake. Stop when the script prints `nothing to do`, or the
   run limit is met.

## Rules

1. Write no text to the developer during the loop.
2. Never read a diff, an issue, or a log. If you need to know, an agent knows.
3. Never edit a file. Never merge except through the gate.
4. A `status:escalated` WP counts toward the run limit.
5. An agent that stopped with no result: run `.claude/skills/qizzical/scripts/qizzical claim release REF`, then
   step 1 again, so it restarts once. After a second failure, add it to the
   list for the developer.
6. Start an agent only for an action that `next` printed, and only after its
   claim.

## Developer answers

A developer answer in chat is not on GitHub, so `next` and the gate cannot see
it. Record it in the same turn, with the answer word for word:

1. An escalated PR (the answer says fix, or merge as it is):
   `.claude/skills/qizzical/scripts/qizzical decide PR fix --quote "<answer>"` or
   `.claude/skills/qizzical/scripts/qizzical decide PR overrule --quote "<answer>"`.
   `fix` gives a fix round. `overrule` stands the review aside and approves
   the merge.
2. A `needs-human` PR approved, or a file granted:
   `.claude/skills/qizzical/scripts/qizzical approve PR --quote "<answer>" [--paths a,b]`. With `--paths` it adds
   the files to the Owned files of the issue and comments `Scope granted:`.
   `--grant-only` records a grant with no merge approval.
   `approve --issue N --quote "..." --paths a,b` records a grant on an issue
   that has no PR yet. A glob needs `--glob`.

Both refuse an empty quote. Write no `gh pr edit` or `gh pr comment` call by
hand.

3. Before you put a scope grant to the developer, give three facts for each
   path: whether it matches `protected` in the settings, which other open PRs
   change it, and whether the change can alter a check that judges the same
   PR (a CI workflow, the guard, or its settings). A grant of such a path is
   a security choice, not bookkeeping: say so. This rule retires when the
   escalation note prints these facts itself.

## End of the run

1. Start the coach (reference/coach.md) unless the developer skipped it.
2. Write one message to the developer: what merged, what waits for them (the
   list, with the delegate's question for each escalation), and what the
   coach opened. Nothing else.
