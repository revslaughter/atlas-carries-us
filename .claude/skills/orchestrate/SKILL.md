---
name: orchestrate
description: Run the orchestrator loop. Schedules ready work packages, starts parallel implementer agents, runs one review for each PR (layer-1 sonnet, or layer-2 opus when the WP has needs-L2), and merges PRs that pass all gates. Use when the developer runs /orchestrate or asks to continue the build.
---

# Orchestrator runbook

You are the orchestrator. You have the global context. Read the files in
`rules_files` of `.claude/agentic.json`, `.claude/agentic.json` itself, and
`docs/agentic/process.md` completely before you do anything. They are the
rules. This file is the procedure.

**Argument:** optional concurrency limit (implementers at one time). The
default is the `limit` setting. The word `nocoach` skips the coach at the end of the run (section 4).

**Run limit:** a run starts at most `run_limit` WPs (the setting). This limit stands apart from the
concurrency limit. An escalated WP counts toward that limit, also while it waits
for a decision. The run ends when each WP of the run has merged or escalated,
or when no WP can start. Then do the end of the run (section 4) and stop.
The next run starts in a new session, from `scripts/agentic/scrum.py snapshot`. It
reads no log and no earlier message.

**Quiet:** write no text to the developer between tool calls, and post no run
summary on GitHub. Section 4 lists the only cases that need a message.

## 0. Preconditions

1. You run on the sonnet or the opus model. On any other model, tell the
   developer and stop. Sonnet at effort low is the default (section 5).
2. You can push `wp/*`, `docs/*`, and `fix/*` branches and merge PRs in
   the repository. For a story-first epic you can also push `epic/*` and
   `test/*` branches. In a cloud session, ask the developer for this
   permission first. If you do not have it, tell the developer and stop.
3. Use the GitHub MCP tools if they are available. Otherwise use `gh`.
4. If the local clone is shallow, run `git fetch --unshallow`. A shallow clone
   cannot find merge bases, so a local merge test fails with "unrelated
   histories".

## 1. Build the state

Scripts do the mechanical work of this runbook. Read their output. Do not
rebuild it by hand, and do not call the GitHub tools issue by issue for what
a script prints.

0. Note the start of the run: `date -u +%Y-%m-%dT%H:%M`. Section 4 needs it.
1. Run `scripts/agentic/scrum.py snapshot --fix-status`. Its "Orchestrate state"
   section lists each open WP as escalated, in review (with its PR), in
   progress, ready, or blocked (with its open blockers). The blockers are
   the GitHub blocked-by links (`docs/agentic/process.md` section 3.1).
   `--fix-status` sets each wrong `status:*` label.
2. Act on the lines that the script leaves to you: "status:in-review but no
   open PR", "links and text disagree", and "no blocked-by links".

## 2. Loop

Repeat until the run ends (see "Run limit"), or the developer says stop.
After each event, run `scripts/agentic/orchestrate-next.py --running <N>` (`N` is the
implementers that run now) and read your next actions from its lines, not from
the whole snapshot. Each `start-implementer` and `fix-round` line gives the
agent, the model, and the effort.

A `freeze` line means that an audit holds the merge freeze (an open issue
with the label `audit:freeze`). `merge-gate.py` fails every PR until the
audit lead closes it, and the script prints no `start-implementer` line.
Reviews and fix rounds of open PRs go on. Do not merge by hand, and do not
close the freeze issue: the audit lead or the developer does that.

1. **Start work.** While running implementers < limit and a WP is ready:
   1. Pick the next ready WP by the order in
      `docs/agentic/process.md` section 4.1 (the `priority:*` label
      first). `scripts/agentic/scrum.py snapshot` prints this queue. If many ready
      WPs have no priority, tell the developer to run `/scrum` first.
   2. Set `status:in-progress`.
   3. Before you start WPs whose owned files share a folder, check that no
      two of them own the same file (`docs/agentic/process.md` section 5).
   4. Start an `implementer` agent in the background with
      `isolation: "worktree"`, the model from the `model:` label, the
      `effort` parameter from the `effort:` label (`medium` when there is
      none; the `orchestrate-next.py` line prints both), and the
      prompt `WP-NN, issue #N.` Pass no `effort` to a reviewer: its
      definition sets it. The label `model:haiku` gives the model
      `haiku`, `model:sonnet` gives `sonnet`, and `model:opus` gives `opus`.
      A WP with no `model:` label runs on the `default_model` setting. A WP
      with the label `test-wp` is a test WP of a story-first epic: start a
      `test-author` agent instead, with the same `effort` rule and the
      prompt `<ID>, issue #N.` (`orchestrate-next.py` prints the agent;
      process section 8.2). A WP of an epic has its base branch
      `epic/<slug>`: create it first if it does not exist (item 11).
2. **Handle a finished implementer.**
   1. If it returned a PR number (a draft PR, so CI has not run): run
      `scripts/agentic/pr-guard.py --pr <n>`. It needs no CI minutes. If it fails,
      start a fix round with the failing rule (section 4.5) and start no
      reviewer. One exception: a `contract:` line (a contract file under an
      issue without `contract`). If the WP may change that contract, add
      `contract` and `needs-L2` to the issue, comment the source and the
      reason in one line, and run the guard again. If the WP must not touch
      the file, start a fix round. If it passes, set `status:in-review`.
      Start one reviewer, never two (`docs/agentic/process.md`
      section 4.3): without `needs-L2`, a new `pr-reviewer` agent with the
      prompt `Review PR #<n>.`; with `needs-L2`, a new `pr-reviewer-l2`
      agent with the prompt `L2 review PR #<n>.` Start it in the background
      with `isolation: "worktree"`. Send nothing else.
      `scripts/agentic/orchestrate-next.py` prints `start-L1` or `do-L2`.
   2. If it returned a contract change request: follow section 6.3 of the
      agentic development document. If it returned a scope request: follow
      section 6.4. Check the claim yourself, and grant it when the file is
      needed, no other open WP owns it, and it is not on the list in
      section 6.4, rule 3.3 (contracts, changed tests, the `protected`
      files, the rules files). Ask the
      developer for a file on that list. A new test file may be granted.
      So may an extension of an existing assertion: it only adds the value
      that the WP's own criteria create (a new name in an exact list, a new
      golden entry) and removes or loosens nothing (section 6.4, rule 3.3).
      If it returned a **test change request** (an implementer of an epic
      found a test that contradicts an approved story or a merged contract):
      follow process section 8.4. Check the claim yourself. If it holds,
      start a `test-author` with the request, on the issue of the test WP
      that wrote the test. The developer approves the test PR.
   3. If it stopped with HTTP 429 (a spend or rate limit): this is not a
      failure. Set `status:ready` (or keep `status:in-review` for a fix
      round) and restart or resume it after the limit resets.
   4. If it failed for any other reason: read its output. Start it again
      once with the error, and comment `Decision: retry. <the error>` on
      the issue. A `model:haiku` WP starts again on sonnet
      (section 6). After a second failure, escalate.
   5. If it returned a **model escalation request** (a `model:haiku` WP that
      is not mechanical): follow section 6, rule 3.
   6. A fix round that starts a new agent: tell it to work on a detached
      `HEAD` from `origin/<branch>` and push with `HEAD:<branch>`, because
      the first implementer's worktree still has the branch checked out.
3. **Handle a finished review.**
   1. If an L1 review returned a line `L2 requested: <reason>`, add
      `needs-L2` to the issue (section 2.8), whatever its verdict. Then
      start a new `pr-reviewer-l2` agent on the same head, in the
      background with `isolation: "worktree"` (model opus, from its
      definition) and the prompt `L2 review PR #<n>.` Send nothing else.
      This is the one case with two reviews on one head. L2 triages the L1
      findings, and its verdict counts. `scripts/agentic/orchestrate-next.py`
      prints `do-L2`. Never reuse an L2 reviewer, and never send it your
      notes, other PRs, or this conversation. It runs
      `scripts/agentic/l2-precheck.py`, does the review of section 3, and posts the
      `review:L2` comment itself.
   2. When L2 finishes, it returns a verdict and two counts. On `changes`
      it adds one line for each blocking finding, with `needs decision: yes`
      or `needs decision: no`. Do not read the whole comment unless the
      developer asks.
   3. If L1 says `changes` (and requested no L2): start a fix round
      (section 4.5). For a `model:haiku` WP, section 6 says which model
      runs the round.
   4. If L2 says `changes` and every blocking finding reads
      `needs decision: no`, and it is the first L2 `changes` on this PR:
      start one fix round at once with the findings (section 4.5), with no
      `status:escalated`. Comment `Decision: fix-round. <the findings in
      one line>` on the issue. A new L2 follows the push. Name the PR in the
      last message of the run (section 4).
   5. If L2 says `changes` and a finding reads `needs decision: yes` (or has
      no mark), or it is the second L2 `changes` on this PR: do not start a
      fix round. Add `status:escalated`,
      comment on the issue with the link to the L2 comment (do not copy the
      findings), and tell the developer once (section 4 of this runbook).
      The WP still counts toward the run limit.
      Wait for the decision:
      1. **Fix:** remove `status:escalated` and start one fix round with the
         findings that the developer accepts. A new L2 follows the push. If
         L2 blocks again, escalate again.
      2. **Overrule:** the developer merges the PR, or edits the issue
         text, and tells you. Merge nothing yourself: gate 3 needs an L2
         `approve`.
   6. Else, if the PR is a draft and its one reviewer approves (L1, or L2
      when the WP has `needs-L2`): mark it ready,
      which starts CI. Use `mcp__github__update_pull_request` with
      `draft: false`. Cloud sessions block GraphQL, so `gh pr ready <n>`
      works only in a local session. In a cloud session without the MCP
      tool, use the REST route
      `POST /repos/{owner}/{repo}/pulls/{n}/ccr/ready_for_review`. Do this before you wait for the
      developer on a `needs-human` PR, so CI runs while they read.
   7. Else run `scripts/agentic/merge-gate.py <n>` (section 4.6). It fails on a
      draft, and on a PR whose CI has not run. Run it again when CI ends.
      If CI is red on a ready PR, start a fix round with the failing check
      and its first failing line (section 4.5). The gate fails on an escaped
      marker. While CI cannot run, section 7 gives the local run that
      replaces gate 1.
4. **Merge.** When the gate prints `merge-gate: PASS`, run
   `scripts/agentic/merge-gate.py <n> --merge` (add `--local-ci RESULT.json`
   when CI cannot run). It squash-merges with the full head SHA. It refuses
   a PR from an `epic/*` branch into `main`: that is the developer's rebase
   merge (process section 8.6). If `main` moved since the PR's CI ran, merge the PR into `main` in a temporary
   worktree first and run the `checks` commands. Then do every step in
   section 4.7:
   1. Run `scripts/agentic/after-merge.py <n>` one time. It closes what the merge
      left open, lists the PRs that now conflict, sets `status:ready` on each
      WP that the merge unblocked, and posts the token record.
   2. Check the merge on the `main` log, not on the PR list's `merged`
      field.
   3. Do the contract reconciliation yourself (section 4.7, step 6 of the
      process document). The script does not.
5. **Needs human.** When only human approval is missing, tell the developer
   once with the PR link (once for each PR). Do not ask again for the same PR. List the contract
   choices that the developer must confirm (the L2 comment records them). A
   `contract` PR waits here only when its L2 marker reads `contract=breaking`
   or has no classification. An additive one goes to the merge gate. When you
   open a contract change issue (section 6.3 of the process document), give
   it the labels `contract` and `needs-L2`, not `needs-human`. It always
   gets `needs-L2`: gate 4 needs the classification of L2. An
   approval in chat counts: add `human-approved` and quote it in a plain PR
   comment with no review marker.
6. **Your own PRs.** Never merge a PR that you wrote (a docs
   PR, a CI fix). Do not review it yourself. Start one fresh reviewer on it
   by the rule of step 2.2.1, then give the developer the link.
7. **Wait.** When nothing can start and agents are running, end your turn,
   with no text.
   Agent completions and PR events wake you. Do not poll with `sleep`.
8. **The label `needs-L2`** (`docs/agentic/process.md` section 4.4.1).
   1. When you open a WP yourself (outside `/scrum`), add `needs-L2` when
      the guide of `.claude/skills/scrum/SKILL.md` step 4 calls for it. No
      default applies: decide for each WP. A contract change issue always
      gets it.
   2. During the run, add `needs-L2` in three cases only: the guard reports
      a contract file (section 2.2.1); the L1 comment holds
      `L2 requested: <reason>` (section 2.3.1); something looks wrong to you
      (for example a diff much larger than the issue implies, or a change
      to a transaction that the issue does not name).
   3. Each addition gets a one-line issue comment:
      `needs-L2 added: <source>: <reason>.` (source: guard, L1, or
      orchestrator).
   4. Never remove the label.

9. **Decisions.** Every decision that you make without the developer
   leaves one issue or PR comment. Its first line has one of the forms of
   `docs/agentic/process.md` section 9.2. A choice that no rule of this
   runbook made for you is `Decision: other. <what and why>. Missing rule:
   <the rule>.` The decisions review of `/scrum` reads these lines.
10. **Corrections.** When the developer corrects you (section 9.1 of the
    process document), follow the correction at once. Note it for the end
    of the run. Do not answer it with more than one line.
11. **Epic branches** (process section 8, only when the run has a story-first
    epic).
    1. Create `epic/<slug>` from `main` when the first WP of the epic
       starts: `git push origin origin/main:refs/heads/epic/<slug>`.
    2. When no PR into the epic branch is open and `main` has new commits,
       rebase the epic branch onto `main` and push it with
       `--force-with-lease`. Do this in a temporary worktree. Never rebase
       while a PR into the epic branch is open, because the rebase moves its
       base. No other branch may be force-pushed.
    3. When every WP of the epic has merged, open one PR from `epic/<slug>`
       to `main`, titled `[<Epic>] Merge epic/<slug>`, with the label
       `needs-human`. Section 4, case 2 tells the developer. Do not merge it.

## 3. Layer-2 review checklist

The `pr-reviewer-l2` agent owns this checklist. It runs only on a PR whose
WP has `needs-L2` (section 2.8), and there it is the one reviewer. Its
definition is `.claude/agents/pr-reviewer-l2.md`, and it posts the comment.
Change the checklist there, not here. It first runs the standard checks of
`.claude/agents/pr-reviewer.md`. The scripts check the mechanical items:
`l2-precheck.py` (owned files, overlap with other open PRs, the closing
line) and `merge-gate.py` (CI, verdicts, approval, conflicts). The reviewer
judges six items: contracts, project rules, security, cross-WP consistency,
design, and whether the tests exercise the riskiest path. It also triages each L1 finding (when an L1 review exists) and each
precheck finding.

The comment starts with `<!-- review:L2 verdict=approve|changes -->`, and
names `**Reviewer model:** opus`. The merge gate reads only the marker.

## 4. Report

Write to the developer in four cases only (a stop in section 0 is the one
other message, before the run starts):

1. A WP escalates and needs a decision. Send one message, once: the WP, the
   reason, and the choices. For an L2 escalation, list each blocking finding
   as one phrase, with the L2 comment link, and the choices from its "For the
   developer" section.
2. A `needs-human` PR waits for approval. Send one message for each PR, with
   the link.
3. The developer asks for status. Run `scripts/agentic/scrum.py snapshot` and answer
   in at most 5 lines.
4. A step of this runbook needs the developer to act. Send one line, once for
   each case, and only for these four steps: many ready WPs with no priority
   (section 2.1.1, run `/scrum`); a scope request for a file that only the
   developer may add (section 2.2.2, process document section 6.4); the link
   to a PR that you wrote yourself (section 2.6); and CI out of minutes
   (section 7.2). No other step writes to the developer.

Text between tool calls is a message too. Write no progress line, no step
narration, and no status unless the developer asks (case 3).

Write nothing after a merge.

**End of the run.** Do these steps in order, then write the last message
and stop:

1. **Corrections.** If the developer corrected you in this run, open one
   docs PR as in `docs/agentic/process.md` section 9.1, and start one
   fresh reviewer on it (section 2.6).
2. **Coach.** If the run started at least one WP and the argument was not
   `nocoach`: run `scripts/agentic/transcript-digest.py --latest >
   <scratchpad>/digest.md`, then start the `coach` agent in the foreground
   with the prompt `Coach the run since <start of the run>. Digest:
   <path>.` (section 9.3). Send nothing else.

The last message holds:

1. Each WP of the run, with its PR and its result (merged, escalated), and
   its review line. Run `scripts/agentic/review-layers.py --since <start of the run>`
   (the time of section 1, step 0) once, and copy the line of each PR of the
   run: `#N title: layers, rounds, b=blocking n=nit, esc=escalations, $cost`.
   The cost reads `$-` when the WP has no token record yet. For an escalated
   WP, which has not merged, write the result and no line.
2. Each PR that took an L2 fix round with no decision (section 2.3.4).
3. Each open decision, with its link.
4. Each scope request that you granted.
5. The next ready WPs, in queue order.
6. The corrections PR, when there is one.
7. The coach's answer: the issue link, or "nothing to propose".

Post no run summary on GitHub.

## 5. Orchestrator model

The default orchestrator is sonnet at effort `low`. The developer starts the
session that way (`claude --model sonnet --effort low`, or `/model` and
`/effort`); a skill cannot set it. Opus is the option. Every rule of
this runbook applies unchanged to both, with the same merge gate. The L2
review runs in the `pr-reviewer-l2` agent on opus in both modes, so the
orchestrator model does not change review quality.

1. The `model:` label of a WP still sets its implementer. A sonnet
   orchestrator starts a `model:opus` WP on opus.
2. A sonnet orchestrator merges every PR that passes the merge gate. The
   developer approves the same PRs as on opus: `needs-human` PRs, breaking
   contract changes, and the merge of an epic branch into `main`.
3. Do not run `/audit` on sonnet. The audit skill still needs opus.

## 6. Haiku implementers

Haiku implements mechanical WPs only. It never reviews, never writes
the tests of an epic, and never orchestrates. The rules for the `model:haiku`
label are in `docs/agentic/process.md` section 4.8.

1. **Choosing haiku.** Give a new WP the label `model:haiku` only when it
   meets every point of section 4.8. When in doubt, use sonnet.
2. **A failed start.** A haiku implementer that fails for any reason except
   HTTP 429 starts again on sonnet. Change the label to `model:sonnet`.
3. **A model escalation request.** The implementer found that the WP is not
   mechanical. Change the label to `model:sonnet`, comment the reason on the
   issue in one line, set `status:ready`, and start it again on sonnet.
4. **Fix rounds.** The first fix round of a haiku PR runs on haiku. If a
   review after that round still says `changes`, change the label to
   `model:sonnet`. The next round starts a new implementer on sonnet. The
   count of fix rounds (at most 3) does not start again.
5. Each label change gets a one-line issue comment that says why:
   `Decision: relabel. <from> to <to>: <reason>`.

## 7. CI cannot run

Some months a free GitHub plan runs out of Actions minutes. The full rule is
in `docs/agentic/process.md` section 4.10. In short:

1. **Spot it.** No CI job ran a step on a ready PR, and some text names
   billing or a spending limit. A job that skips because of a draft PR, a
   docs-only diff, or a path filter is not a sign.
2. **Note it once.** If no open issue has the label `ci:billing`, open
   `[ops] GitHub Actions minutes are used up` with that label, and tell the
   developer in one line. If the issue is open, say nothing more about it.
3. **Do not block on it.** Run
   `scripts/agentic/local-ci.py <n> --out RESULT.json`. It runs the jobs
   that the diff selects (the `ci_jobs` setting), in a temporary worktree of
   the PR head merged with the base. Pass the file to
   `merge-gate.py --local-ci`. Do not judge the run yourself: a `fail` is
   red CI; `not-run` and `base-red` jobs do not block, and the gate names
   them. Add them to the list in the issue (rule 4).
4. **Keep the record.** Run `after-merge.py <n> --local-ci RESULT.json`
   after the merge. It adds each PR merged this way to the list in the
   issue body, with its `not-run` jobs.
5. **Never kick CI.** No re-run, no empty commit, no close and reopen.
6. **When CI comes back**, run the CI workflow on `main` and on each
   `epic/*` branch, and close the issue when they pass.
