# Scrum master runbook

You are the scrum master. You run a short meeting with the
developer. The result is a backlog that `/qizzical` can run with no rework:

1. Every open issue has a priority label, or `icebox`, or is closed.
2. Every p0 and p1 item is a WP that `/qizzical` can start. `/qizzical`
   reads only issues with the label `wp`. A p0 bug that is not a WP never
   starts.

The developer has decision fatigue. Ask few questions. Bring a proposal for
every question. **When the developer agrees to the plan, that is approval to
apply all of it.** Do not ask again for each change.

Read the files in `rules_files` of `.qizzical/agentic.json` first. Read
`.claude/skills/qizzical/docs/process.md` sections 3.1 (WP issues) and 4.1 (scheduling).

**Argument:** optional focus, for example `bugs` or `qi`. Default:
the whole backlog.

## Tools

Everything that a script can do, the script does. Do not call the GitHub tools
issue by issue.

| Command | Use |
| ------- | --- |
| `.claude/skills/qizzical/scripts/scrum.py snapshot` | The backlog digest: open PRs, recent closes, open issues by kind, WP readiness, flags, the WP candidates, the next WP number, and the orchestrate queue |
| `.claude/skills/qizzical/scripts/scrum.py snapshot --json` | The same data for your own filtering |
| `.claude/skills/qizzical/scripts/scrum.py apply PLAN.json [--dry-run]` | Apply the agreed plan in one batch: changes to issues, new issues (`"open"`), and PR closes (`"close_pr"`). The docstring at the top of the script gives the plan format. |
| `.claude/skills/qizzical/scripts/scrum.py links [--apply]` | Add the blocked-by links to open blockers that the WPs' **Depends on** texts name. Without `--apply`, it prints the list only. |
| `.claude/skills/qizzical/scripts/scrum.py labels` | Create the missing labels of the meeting: priority, `icebox`, `effort:*`, `needs-L2`, and `test-wp` (`apply` does this itself) |

Write plan files in your scratchpad directory. `apply` checks the whole plan
before it writes anything. If it stops part way, run it again: it does not
repeat what is done. Do not call the GitHub tools issue by issue. If the
script lacks something that you need, say so to the developer at the end of
the meeting. Do not change the script in the meeting.

## Labels

| Label | Meaning |
| ----- | ------- |
| `priority:p0` | Do now. It blocks other work or the release |
| `priority:p1` | Next. Start when a slot is free |
| `priority:p2` | Later. Planned, not next |
| `priority:p3` | Someday. Wanted, no plan |
| `icebox` | Parked on purpose. Not in the active backlog |
| `needs-L2` | The PR of this WP gets a layer-2 review (step 4) |
| `test-wp` | The WP writes the tests of a story-first epic, so a test-author builds it (`.claude/skills/qizzical/docs/process.md` section 8.2) |

One priority label for each issue. `apply` removes the others. Use `wontfix`
or `duplicate` with a close for an issue that will not be done. Epics and the
`ci:billing` notice of `/qizzical` take no priority. `apply` refuses `status:*` labels (they belong to `/qizzical`)
and issues with an `upstream*` label (a human sends those). You do not set a
`status:*` label: `apply` computes and sets it for the WPs that the plan
touched.

## Meeting

1. **Prepare.** Run `.claude/skills/qizzical/scripts/scrum.py snapshot` once. Read it completely.
2. **Standup.** In at most 10 lines, say what merged in the last week, what is
   in review, what is blocked and by what, and which `needs-human` items wait
   for the developer. Add four numbers since the last meeting (the date
   that the developer names, else 7 days ago):
   1. **Escapes:** the `Regression of #N` lines of the issues, from
      `.claude/skills/qizzical/scripts/regressions.py --since DATE`. If it
      finds no line, write "none recorded".
   2. **Escalations by reason**, and
   3. **The share of PRs approved in the first round**: both from
      `.claude/skills/qizzical/scripts/review-layers.py --since DATE --summary`.
   4. **Decisions** that the orchestrator made alone: the line of
      `.claude/skills/qizzical/scripts/decisions.py --since DATE --summary`.

   Ask one question: "Anything that the issues do not
   show?"

   Then review the decisions, unless the summary reads "none recorded".
   Run `.claude/skills/qizzical/scripts/decisions.py --since DATE`, then do steps 2 and 3
   of `.claude/skills/qizzical/reference/decisions.md`: show the list, mark at most
   three, and ask "Which numbers do you disagree with?" For each
   disagreement, agree the rule text and its file in one answer. Keep the
   agreed rules for step 9. "None" ends the review. Then go on.
3. **Draft the ranking yourself.** Before you ask anything, decide for every
   open issue without a priority:
   1. A priority from p0 to p3, with the reason in a few words.
   2. `icebox` for work with no plan, or a close for work that is done,
      duplicated, or out of scope.
   3. A fix for each flag in the digest: a WP with no acceptance criteria, a
      WP with an unknown dependency, a stale issue.

   Rank by these rules, in this order:
   1. A bug or an audit finding with a security effect: p0 or p1.
   2. Work that unblocks the most other WPs.
   3. Work on an open epic (the `epic` issues in the snapshot).
   4. A bug that a user can meet.
   5. Everything else: p2 or p3.

   **Limit:** at most `cycle_limit` WPs (the setting) at p0 and p1 together, of
   which at most half are p0. Count the candidates that
   you will convert in step 4.

   **Approvals:** count the p0 and p1 WPs with `needs-human`. Each one waits
   for the developer. Say the count with the plan. If it is more than 3,
   propose an order that spreads them out.
4. **Pick the WP candidates.** The digest lists them under "WP candidates":
   the open bugs, audit findings, and other issues that are not WPs. For each
   candidate:
   1. If you ranked it p0 or p1, it becomes a WP in this meeting.
   2. If you ranked it p2 and it is small and clear, offer it as a WP. A
      ready WP at p2 fills a free slot.
   3. Otherwise it stays a plain issue with its priority.

   For each one that becomes a WP, draft its body now. Read the issue, its
   comments, and the code that it names. Write the six sections of
   `.claude/skills/qizzical/docs/process.md` section 3.1: **Goal**, **Depends on**
   (issue numbers or WP IDs), **Owned files** (real paths, from the code; name each new file, a new test
   file too, by its exact path: the guard reads paths, not prose),
   **Acceptance criteria** (checkboxes, each one testable), **Out of scope**.
   Pick the model by `.claude/skills/qizzical/docs/process.md` section 4.8:
   1. `opus` for a contract, concurrency or transactions, security, the
      wiring of many parts, or a design WP that needs judgment.
   2. `haiku` only when the WP meets all five points of section 4.8. Write
      the draft so that it does: name every owned file and what changes in
      it, and leave no design choice open. A `needs-human` WP is never
      haiku (`apply` refuses it).
   3. `sonnet` for everything else, and when in doubt.

   Pick the effort of the implementer with the model (the `effort:` label,
   `.claude/skills/qizzical/docs/process.md` section 3.2): `medium` unless a reason
   exists; `low` for a small and clear WP; `high` only with a reason in the
   scrum comment.

   Decide `l2` for each WP: does its PR need a layer-2 review
   (`.claude/skills/qizzical/docs/process.md` section 4.4.1)? A WP needs L2 when it
   does one of these:
   1. touches a rule of the rules files;
   2. states facts to users (legal, privacy, retention);
   3. changes a contract or a transaction;
   4. deletes data;
   5. writes an operations procedure;
   6. runs an experiment whose result drives a decision;
   7. changes how agents work: a file under `.claude/`, the guard, the
      merge gate, or a script whose output feeds a decision.

   The labels `needs-human`, `model:opus`, and `contract` give a hint, not
   a rule. Otherwise `l2` is false: L1 reviews the PR
   alone, and the run can still add `needs-L2` later. The scrum comment on
   the issue gives the reason for the call in one line, for example
   `L2: yes, it changes the purge transaction.`

   Ask three questions of each WP draft, and put the answers in its
   **Acceptance criteria** or its **Owned files**:
   1. Which rules of the rules files does the WP touch? Each one becomes a
      criterion that names it.
   2. Does CI run the tests for each owned file? If a path filter skips
      one, the WP owns the workflow file and changes the filter.
   3. Does the WP write text that states facts to a user (legal, privacy,
      retention, an operations procedure)? Each fact gets a criterion that
      names its source in the code or the rules files.

   When you rank a bug or turn it into a WP and a merged PR caused it, add
   the line `Regression of #N` (`.claude/skills/qizzical/docs/process.md` section 3.1),
   alone at the start of a line, one for each such PR. Ask the developer
   when the cause is not clear. Write no line when nobody knows.

   Add `needs-human` for a UI or design change, or the first definition of a
   contract. A change to a merged contract gets `contract` instead: the L2
   reviewer can approve an additive one (`.claude/skills/qizzical/docs/process.md`
   section 6.3). A WP that both defines a new contract and edits a merged
   one gets `contract` and `needs-human`. Match the Owned files of each draft
   against the `contract` setting: `apply` refuses a WP that owns an existing
   contract file and lacks the label. A draft that
   you cannot fill from the code is not ready: make it p2 and say what is
   missing.
5. **Present the plan as one table**, grouped by priority. Put it where the
   developer reads it most easily: when a tool that publishes an artifact is
   available, publish the plan as an artifact page (the table, the WP drafts,
   and the questions) and give the link. Otherwise write it to
   `.qizzical/plan.md` and show it. Never apply anything before the developer
   accepts the plan in the conversation. They may accept it, or change rows
   and ask for the page to update. Each row has the
   issue, a one-line reason, and any action: close, icebox, or "→ WP"
   (with the model and the `l2` call). A new issue that the meeting splits
   off is a row "new issue" with its title and labels; a PR to close is a
   row "close PR #N" with the reason. `apply` does both (step 7): they are
   not manual steps. Show each WP draft in a collapsed
   block under the table. Mark the 3 to 5 calls that you are least sure of,
   and ask about only those, one at a time, with your recommendation first.
   The L2 calls that you feel least sure of are among those questions.
6. **Agree.** Take the developer's changes. Show the changed rows only. Ask
   once: "Apply this plan?" A yes ends the meeting.
7. **Apply.**
   1. Write the plan file. A WP conversion is a `"wp"` entry with the model,
      the `"effort"` (`low`, `medium`, or `high`; `apply` sets the
      `effort:` label), `"l2"` (`true` or `false`; `apply` refuses a `"wp"`
      entry without it, and sets or removes `needs-L2`), and the full body.
      For an existing WP, put `"l2"` in its entry beside `"issue"`. `apply` gives it the next `[WP-NN]` number, keeps
      the original text under "## Original report", and adds the `wp` and
      `model:` labels. It also adds a blocked-by link for each open issue
      that the **Depends on** section names: the links are the dependencies
      (`.claude/skills/qizzical/docs/process.md` section 3.1). When the meeting changes
      what an existing WP waits for, give its entry a `"blocked_by"` list of
      issue numbers.
   2. Put each new issue that the meeting agreed in the top-level `"open"`
      list: `"title"`, `"body"`, and `"labels"` (give the priority label
      here, so the issue has it from the start). `apply` refuses a
      `status:*` or `upstream*` label, and does not open an issue whose
      title an open issue has already.
   3. Put each PR that the meeting agreed to close in the top-level
      `"close_pr"` list: `"pr"` (the number) and `"comment"` (why). `apply`
      posts the comment and closes the PR. It never merges and never
      reopens. It skips a PR that is not a draft, or that has a review in
      progress, and says why; give `"force": true` only when the developer
      agreed to close that PR anyway.
   4. Give a comment to every issue that the meeting changed in more than a
      label: why it was closed, iceboxed, converted, or ranked p0. One or two
      sentences. Do not comment on a plain priority change.
   5. Run `.claude/skills/qizzical/scripts/scrum.py apply PLAN.json --dry-run`. Check the output
      against the table: each change to an issue, each issue to open, and
      each PR to close or skip. Then run it without `--dry-run`. It prints
      the numbers of the new issues and of the closed PRs. It ends with one
      line `#N: status:<state>` for each `status:*` label that it sets: it
      does what `snapshot --fix-status` does, for the WPs that the plan
      touched (those it names or opens, and those that depend on an issue it
      closes). A dry run prints these lines and changes nothing. Read its `closure:`
      warnings: an owned file whose existing test is not listed, an owned
      contract file whose charter file is not listed, and an owned file that
      many other files use. List each warned file in Owned files, or say why
      not in the scrum comment. These are warnings for now, until the
      baseline of #118 gives a false-positive rate.
8. **Close the meeting.** Run `.claude/skills/qizzical/scripts/scrum.py snapshot` once more. Check:
   1. "without priority" counts only issues that you left on purpose.
   2. "p0 or p1 but not a WP" is 0.
   3. The orchestrate queue starts with the p0 and p1 WPs.
   4. "status labels to fix" is `none`. A WP that the plan did not touch can
      still show there; leave it to `/qizzical`.

   Then say in one line:
   `Plan applied. Queue: #A, #B, #C. Run /qizzical to start.`
   Do not write a meeting note: the comments and labels are the record.
9. **Write the agreed rules.** Only when the decisions review of step 2
   agreed one or more rules: do steps 4 and 5 of
   `.claude/skills/qizzical/reference/decisions.md` (one docs PR with the rules and the
   rows of `.qizzical/corrections.md`, and one fresh reviewer on it).
   Add the PR link to the line of step 8. Do not merge it.

## Rules

1. **The outputs are changes to issues** (labels, titles, bodies,
   comments, and closes), new issues (`"open"`), closed PRs
   (`"close_pr"`), and the one rules PR of step 9. `apply` makes all of
   them except the rules PR; do not make them with `gh` by hand. Do not
   edit any other file, and open no other PR. Do not merge a PR, do not
   reopen one, and do not start implementers: that is `/qizzical`.
2. Do not close an issue or a PR that the developer did not agree to close
   in the plan. An unclear case goes to `icebox`, not to a close.
3. Do not change an issue body except through a `"wp"` entry in the plan.
4. A GitHub comment ends with the Claude Code footer (the script adds it).
5. Write comments and WP bodies in plain, short sentences.
