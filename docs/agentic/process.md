# Agentic development

This document defines how AI agents build the project in parallel. It is
the operating manual for the orchestrator, the implementers, the reviewers,
and the coach. The rules files (the `rules_files` setting of
`.claude/agentic.json`) define *what* to build. This document defines *how*
the agents build it.

---

## 1. Overview

```
             Developer (product owner): decides escalations,
             approves needs-human PRs, merges the orchestrator's own PRs
                                   │
   GitHub issues ──────►  Orchestrator  ◄──── CI results
   (1 for each WP)        /orchestrate
                          │      │      │
                  Implementer Implementer Implementer   one worktree each
                          │      │      │
                       Reviewer Reviewer Reviewer       fresh context each
                                   │
                    Coach (end of run): one QI issue
```

1. Every work package (WP) is one GitHub issue, one branch, and one PR.
2. The orchestrator starts every WP whose dependencies are merged.
3. Each implementer works alone in its own git worktree.
4. Each PR gets one review agent for each round, with a fresh context.
   Without the label `needs-L2`, a layer-1 reviewer (sonnet) reviews it.
   With the label, a layer-2 reviewer (opus) reviews it and also runs the
   layer-1 checks. The orchestrator reads only the verdicts.
5. The orchestrator merges when all gates pass. Then it starts the WPs that
   the merge unblocked.
6. A feature set that needs approved tests before code runs as a
   story-first epic on its own branch (section 8).
7. Three loops improve the process itself (section 9).

---

## 2. Roles

| Role | Definition | Model | Context | Writes code | Merges |
| ---- | ---------- | ----- | ------- | ----------- | ------ |
| Orchestrator | `.claude/skills/orchestrate/SKILL.md` | sonnet (default) or opus (4.9) | Whole project, all issues, all PRs | Only small fixes (a conflict in a `deps_files` file) | Yes |
| Implementer | `.claude/agents/implementer.md` | by the `model:` label (4.8) | The rules files, its issue, the code on `main` | Yes, only its owned files | No |
| Test-author | `.claude/agents/test-author.md` | opus | The rules files, its issue, the approved stories, the merged contracts | Tests only, on a `test/*` branch (8) | No |
| Reviewer (L1) | `.claude/agents/pr-reviewer.md` | sonnet | One PR without `needs-L2`, and its issue | No | No |
| Reviewer (L2) | `.claude/agents/pr-reviewer-l2.md` | opus | One PR with `needs-L2`, its issue, the rules files, the contracts, the open PRs | No | No |
| Auditor | `.claude/agents/auditor.md` | per lens (`audit-lenses.md`) | The code at the audit tag, one lens | Scratch tests only, never pushed | No |
| Verifier | `.claude/agents/verifier.md` | the other model | One audit finding | Scratch tests only, never pushed | No |
| Coach | `.claude/agents/coach.md` | sonnet | The transcript digest of one run, its decisions and reviews, the corrections ledger | No | No |
| Developer | — | — | Everything | Yes | Yes |

Auditors and verifiers run only in the adversarial audit between waves
(`/audit`, section 10).

**The orchestrator's own PRs.** The orchestrator never merges a PR that it
wrote (a docs PR, a CI fix, a corrections PR). One fresh reviewer reviews
it, and the developer merges it.

---

## 3. GitHub conventions

### 3.1 Issues

1. Each WP has one issue: `[WP-NN] <title>`. A WP can be a sub-issue of an
   epic issue (label `epic`).
2. Each WP issue has these sections: **Goal**, **Depends on**, **Owned
   files**, **Acceptance criteria**, **Out of scope**.
3. `/scrum` can turn a bug or another issue into a WP in place. The title
   gets the next `[WP-NN]` number, the body gets the WP sections above the
   original text, and the issue gets the `wp` and `model:` labels.
4. **Dependencies are GitHub's blocked-by links.** The links are the source
   of truth. The **Depends on** section says the same in words.
   `scripts/agentic/scrum.py links --apply` adds the links that the text
   names.
5. **A regression names its source.** An issue that repairs the work of a
   merged PR holds one line `Regression of #N` for each such PR, alone at
   the start of a line. `scripts/agentic/regressions.py --since DATE`
   counts them.

### 3.2 Labels

| Label | Meaning |
| ----- | ------- |
| `wp` | This issue is a work package |
| `epic` | This issue groups WPs |
| `model:opus`, `model:sonnet`, `model:haiku` | The implementer model (4.8) |
| `effort:low`, `effort:medium`, `effort:high` | The implementer effort. No label means `medium`. |
| `needs-human` | The developer must approve the PR |
| `needs-L2` | The PR gets a layer-2 review (4.4). Nobody removes it during a run. |
| `contract` | The PR changes a merged contract (6.3) |
| `audit`, `audit:*`, `sev:*` | An audit issue and its state (section 10) |
| `audit:fix` | A fix WP of an audit finding. L2 adds the checks of 10 (item 9 of its definition). |
| `audit:freeze` | The merge freeze of an audit (10). `merge-gate.py` fails every PR while an issue with it stays open. |
| `test-wp` | The WP writes the tests of a story-first epic. The orchestrator starts a test-author for it (8.2). |
| `priority:p0` to `priority:p3` | The developer's priority, set in `/scrum` |
| `icebox` | Parked on purpose. `/orchestrate` does not start it. |
| `QI` | A quality-improvement item: how the project is built. The coach opens these. |
| `status:blocked`, `status:ready`, `status:in-progress`, `status:in-review`, `status:escalated` | The WP state. Only the orchestrator sets these. |

`/scrum` is the only agent that changes `priority:*` and `icebox` labels.

### 3.3 Branches and PRs

1. Branch name: `wp/NN-short-slug`. A PR that is not a WP uses
   `docs/<slug>` or `fix/<slug>`. A story-first epic has its own names
   (8.1).
2. The PR base is `main`, or `epic/<slug>` for a WP of a story-first epic
   (section 8). PRs never stack on other WP branches.
3. Every PR follows [`pull-requests.md`](pull-requests.md).
4. **A PR that closes an issue leads with it.** The first line of the body
   is `Closes #<issue>`, one line for each issue. No other closing keyword
   appears in the body. A WP PR closes exactly its own issue.
5. Merge method: squash. The squash title is the PR title.

### 3.4 Review verdicts

All agents may post as one GitHub account, and GitHub does not let an
account approve its own PR. So agents post verdicts as PR comments with a
machine marker on the first line:

```
<!-- review:L1 verdict=approve -->
<!-- review:L1 verdict=changes -->
<!-- review:L2 verdict=approve -->
<!-- review:L2 verdict=changes -->
```

The latest comment of each layer is the current verdict. A new push makes
all earlier verdicts stale, with one exception: an orchestrator merge
commit that changes only `deps_files` keeps the verdict.

An escaped marker (`&lt;!--`) is not a verdict. `merge-gate.py` fails on
one and names the comment.

Human approval is one of: a GitHub "Approve" review from the developer; the
label `human-approved`; a message from the developer to the orchestrator
("I approve 68"), which the orchestrator records with the label and a
quote in a PR comment.

---

## 4. Work package lifecycle

```
status:blocked ──deps merged──► status:ready ──start──► status:in-progress
                                                            │ draft PR
                                                            ▼
     closed ◄──merge── gates pass ◄── one review ◄── status:in-review
                                          │
                                          └── changes ──► fix round
                                                             │ still failing
                                                             ▼
                                                      status:escalated
```

### 4.1 Scheduling

1. A WP is **ready** when none of its blocked-by links points to an open
   issue. `scripts/agentic/scrum.py snapshot` prints the state of every
   open WP.
2. The orchestrator runs at most `limit` implementers at once, and starts
   at most `run_limit` WPs in one run (settings).
3. Order among ready WPs: lower `priority:*` first (no label comes last;
   `icebox` never starts), then the critical path (a judgment), then the
   lower WP number.
4. A WP with `status:escalated` does not hold a slot.

### 4.2 Implementation

1. The orchestrator starts an `implementer` agent with
   `isolation: "worktree"`, the model of the `model:` label, and the
   prompt `WP-NN, issue #N.` The implementer reads the rest itself.
2. The implementer changes only its **Owned files**. For another file it
   returns a **scope request** (6.4). For a contract change it returns a
   **contract change request** (6.3).
3. The implementer runs the `checks` commands before it pushes.
4. The implementer opens the PR as a **draft** and returns its number. CI
   does not run on a draft (4.11).
5. The implementer and then the orchestrator run
   `scripts/agentic/pr-guard.py --pr <n>`. A failure is a fix round, and no
   reviewer starts until the guard passes.

### 4.3 Layer 1: independent review

0. **One reviewer for each round.** L1 for a WP without `needs-L2`, L2 for
   a WP with it, never both. One exception: when `needs-L2` arrives after
   an L1 review, L2 follows on the same head, and its verdict counts.
1. The orchestrator starts a **new** `pr-reviewer` for each round, with
   `isolation: "worktree"` and the prompt `Review PR #<n>.` It sends no
   notes, other PRs, or conversation.
2. The reviewer reads only the PR, its issue, and the code that the diff
   calls. It runs the `checks` itself, because a draft has no CI.
3. It posts one comment with the marker, a verdict, and numbered findings,
   each `blocking` or `nit`. One `blocking` finding makes the verdict
   `changes`.
4. It can end with `L2 requested: <reason>`. The orchestrator then adds
   `needs-L2` and starts L2 on the same head.

Why this layer exists: it has no knowledge of the plan. It reads the code
as a new maintainer would.

### 4.4 Layer 2: independent review

A new `pr-reviewer-l2` reviews each round of a WP with `needs-L2`. It runs
the L1 checks, `scripts/agentic/l2-precheck.py`, and then judges what L1
cannot see: contracts, project rules, security, cross-WP consistency, the
design under concurrency and load, and whether a test exercises the
riskiest path. It triages each L1 finding. On a contract change it
classifies the change as `contract=additive` or `contract=breaking`.

For each blocking finding it writes `needs decision: yes` only when the
fix needs: (1) a file that only the developer may grant (6.4, rule 3.3);
(2) a change to a merged contract or a project rule; (3) a change to the
goal of the WP; or (4) a choice between fixes with different results for
users. Else `needs decision: no`.

#### 4.4.1 Who sets `needs-L2`

L2 costs more, and most L2 runs on low-risk WPs find nothing. So a
judgment, not a fixed list, decides.

1. `/scrum` decides for each WP that it creates or ranks.
2. Whoever opens a WP outside `/scrum` decides the same way. A contract
   change issue always gets it.
3. During a run the orchestrator adds it when the guard reports a contract
   file, when L1 writes `L2 requested:`, or when something looks wrong.
   Each addition gets the comment `needs-L2 added: <source>: <reason>.`

### 4.5 Fix rounds

0. When the one reviewer approves a draft, the orchestrator marks it ready
   and CI starts. A red CI starts a fix round with the failing check and
   its first failing line.
1. L1 `changes`: a fix round with the findings, sent to the same
   implementer or to a new one on the PR branch.
2. L2 `changes` where every blocking finding reads `needs decision: no`,
   and it is the first L2 `changes` on the PR: one fix round at once, with
   the comment `Decision: fix-round. ...` (9.2).
3. L2 `changes` with a `needs decision: yes` (or no mark), or a second L2
   `changes`: the orchestrator adds `status:escalated`, links the L2
   comment on the issue, and asks the developer: fix, or overrule.
4. After each fix push, one new reviewer by the same rule.
5. After 3 fix rounds without a pass, the WP escalates.

### 4.6 Merge gate

`scripts/agentic/merge-gate.py <n>` checks, on the current head:

0. The PR is not a draft.
1. CI is green and at least one job ran; or the PR is docs-only (every file
   matches `docs_only`); or CI cannot run and a local run passed (4.10).
2. Without `needs-L2`: the latest L1 verdict is `approve`.
3. With `needs-L2`: the latest L2 verdict is `approve`. A latest L2
   `changes` fails the gate with or without the label.
4. `needs-human`: the developer approved. `contract`: the L2 marker reads
   `contract=additive`, or the developer approved.
5. The PR has no merge conflict.
6. No audit holds the merge freeze: no open issue has the label
   `audit:freeze` (10). The gate names the issue. It applies to every PR, a
   docs-only PR too. When the gate cannot read the issues, it fails.

With `--merge` it squash-merges with the full head SHA. It refuses a PR
from an `epic/*` branch into `main`: the developer merges that PR (8.6).

### 4.7 After a merge

1. Run `scripts/agentic/after-merge.py <PR>` once. It closes the WP issue
   and its epic if needed, lists the PRs that now conflict, sets
   `status:ready` on each WP that the merge unblocked, and posts the tokens
   and fix rounds of the WP as a comment on its issue
   ([`tokens.md`](tokens.md)). The token step finds nothing when no
   transcript on that machine names the WP, and says so.
2. Check the merge on the `main` log, not on the `merged` field of a PR
   list.
3. For each open WP PR: merge `main` into the branch if GitHub reports a
   conflict.
4. **Contract reconciliation.** After a contract WP merges, read every open
   issue that uses that contract. Fix each issue that disagrees with it.
   Give implementers notes as an `Orchestrator note` comment.

The project keeps no status file. `scripts/agentic/scrum.py snapshot`
gives the current state, and the issues and PRs hold the record.

### 4.8 Implementer models

| Label | Use it for |
| ----- | ---------- |
| `model:opus` | Contracts, concurrency, security, wiring, and design WPs that need judgment |
| `model:sonnet` | Every other WP. The usual `default_model`. |
| `model:haiku` | Mechanical WPs only |

A WP gets `model:haiku` only when every point holds:

1. The issue names every owned file and what changes in each one.
2. The WP adds no contract and no name that the issue does not spell out.
3. The change follows a pattern that already exists nearby.
4. The WP touches no permission, auth, transaction, concurrency, data
   migration, or other security code.
5. The issue leaves no design choice open, and has no `needs-human`.

Haiku never reviews, coaches, orchestrates, writes the tests of an epic,
audits, or verifies. A haiku WP moves to sonnet,
with a `Decision: relabel.` comment, when its implementer returns a model
escalation request, fails for a reason other than a rate limit, or still
gets `changes` after its first fix round. The count of fix rounds does not
start again.

### 4.9 Orchestrator model

The default orchestrator is sonnet at effort `low`. Opus is the option.
Every rule holds for both, with the same merge gate. L2 runs on opus in
both modes, so review quality does not change with the orchestrator. The
audit lead (`/audit`, section 10) runs on opus only.

### 4.10 CI cannot run

When GitHub Actions has no minutes (no job ran a step, and some text names
billing), CI cannot run, and that is not a defect of a PR.

1. The orchestrator opens one issue `[ops] GitHub Actions minutes are used
   up` with the label `ci:billing`, and tells the developer once.
2. For gate 1, it runs `scripts/agentic/local-ci.py <PR> --out RESULT.json`
   and passes the file to `merge-gate.py --local-ci`. It does not judge the
   run: the gate reads the file.
3. The script makes a temporary worktree of the PR head merged with the
   current base. A merge conflict is a failure. It always runs the guard
   (`protected-paths`, the copy of this checkout). It then runs each job of
   the `ci_jobs` setting that the changed files select (4.10.1).
4. Each job reads one of these in `RESULT.json`:

   | Status | Meaning | Blocks the merge |
   | ------ | ------- | ---------------- |
   | `pass` | Every command passed | No |
   | `fail` | A command failed, and the PR caused it. This is red CI. | Yes |
   | `base-red` | A command failed on tests that fail on the base too (4.10.2) | No |
   | `not-run` | This machine cannot run the job: a `needs` program is missing, or the job has no commands | No |

5. `after-merge.py --local-ci RESULT.json` lists each such merge in the
   issue body, with its `not-run` jobs. The orchestrator also names the
   `base-red` jobs there.
6. The L1 and L2 reviewers do not block on a check that did not run the
   code (`.claude/agents/pr-reviewer.md`, step 6).
7. It never re-runs jobs, pushes empty commits, or closes and reopens PRs.
8. When CI comes back, it runs CI on `main` and closes the issue.

The same script works before a push, with no PR:
`scripts/agentic/local-ci.py --branch --issue <N>`. It runs the jobs on the
working tree of the current branch (uncommitted and untracked files count)
against `origin/main`, with the body of the issue as the PR body of the
guard. It adds the job `owned-files`, the owned-files check of
`l2-precheck.py`. An implementer can use it in place of the bare `checks`
when a project has several jobs.

#### 4.10.1 The jobs

The jobs are the `ci_jobs` setting of `.claude/agentic.json`: a map from a
job name to its commands and its filter. Mirror the jobs of the CI workflow.

```json
{"ci_jobs": {
  "test": {"run": ["make lint", "make test"], "paths": ["^src/", "^tests/", "^Makefile$"]},
  "web": {"run": ["npm ci", "npm test"], "cwd": "web", "needs": ["npm"], "paths": ["^web/"]},
  "agentic": {"run": ["python3 -B -m unittest discover -s scripts/agentic -p 'test_*.py'"],
              "paths": ["^scripts/agentic/", "^\\.claude/"]}
}}
```

| Key | Meaning |
| --- | ------- |
| `run` | The commands, run in order with `sh -c`. The first failure ends the job. |
| `paths` | Regular expressions. The job runs when a changed file matches one. With no `paths`, the job runs on every change that is not docs-only (every file matches `docs_only`). A diff with no files runs every job. |
| `cwd` | The folder to run in, relative to the root |
| `needs` | Programs that must be on `PATH`. A missing one makes the job `not-run`. |
| `env` | Extra environment variables |

1. With no `ci_jobs`, one job `checks` runs the `checks` commands, on every
   change that is not docs-only.
2. **Base-red.** A failed command whose log names failing tests (the
   `ci_failure_patterns` setting: the defaults read `go test`, `pytest`,
   `unittest`, `vitest`, and `jest`) runs again in a worktree of the base. When
   the base fails every one of those tests, the command is `base-red`: the PR
   did not cause it. The job goes on, so a red base cannot hide a defect
   that the PR adds in a later command. A failure that names no test (a
   linter, a build) is always `fail`.
3. A command that runs longer than `ci_timeout` minutes (default 30) stops
   with exit code 124, and the job fails.
4. The names `protected-paths` and `owned-files` are reserved.
5. Change `ci_jobs` and the CI workflow together (4.11, rule 2).

### 4.11 Keeping CI minutes low

1. **Draft PRs run no CI.** The reviewer runs the checks on the draft. CI
   starts when the orchestrator marks the PR ready.
2. **A job runs only when a changed file can affect it.** Use path filters.
   The `paths` of `ci_jobs` repeat them for the local run (4.10.1).
3. **Every job has a timeout.**

---

## 5. Parallelism design

1. **Contracts first.** WPs that define shared types and interfaces merge
   first, with `needs-human`. Then the work that uses them runs in
   parallel.
2. **One owner for each file.** No two open WPs own the same file. So PRs
   do not conflict, except in `deps_files` (6.2).
   `l2-precheck.py` reports two open PRs that change the same file.
3. **Stubs over waiting.** A layer tests against stubs of the layer below,
   so it waits only for the interfaces.
4. **Start narrow.** Two parallel WPs in separate folders teach more than
   six in one folder.

---

## 6. Rules for conflicts and changes

### 6.1 Merge conflicts

1. The orchestrator merges `main` into the PR branch. It never rebases or
   force-pushes a WP branch that has a PR.
2. A conflict in code that the WP owns goes back to the implementer.

### 6.2 Dependency files

A conflict in a `deps_files` file (a lock file, for example) is expected.
The orchestrator resolves it: take either side, regenerate the file, run
the `checks`, and commit. The merge keeps the review verdict (3.4).

### 6.3 Contract change requests

Contracts (the files that the `contract` setting matches) are frozen after
they merge.

1. An implementer that needs a change stops and reports it.
2. The orchestrator opens `[WP-NNa] Contract change: <summary>` with the
   labels `contract` and `needs-L2` (model:opus), adds a blocked-by link
   from the waiting WP, and sets that WP to `status:blocked`.
3. L2 classifies the change. `contract=additive` with approve and green CI
   passes the gate alone. `contract=breaking` needs the developer.
4. After the merge, the orchestrator reconciles the open issues (4.7) and
   the waiting WP continues.

### 6.4 Scope requests

The Owned files list is a plan, and a plan can be wrong.

1. An implementer that needs a file outside the list stops before it edits
   it, and returns a **scope request**: the file, the change, the criterion
   that fails without it, and the smaller option that it rejected.
2. The orchestrator checks the claim itself: it reads the file and the code
   that needs the change.
3. It grants the request when all of these hold:
   1. The change is needed, and no smaller option works.
   2. No other open WP owns the file. Else it adds a blocked-by link, or
      gives the change to the owner WP.
   3. The file is not on this list, which only the developer grants: a
      contract; a change to an existing test or assertion (an extension that
      only adds the value that the WP's criteria create may be granted); a
      `protected` file; a rules file. A new test file may be granted.
4. To grant: add the file to "Owned files" and comment
   `Scope granted: <file>. <reason>`. Then resume the implementer.
5. To deny: comment `Scope denied: <file>. <reason>`.

---

## 7. Running the system

1. Start a Claude Code session on `main` on sonnet at effort low
   (`claude --model sonnet --effort low`). A skill cannot set this.
2. Run `/scrum` when the backlog needs priorities. Run `/orchestrate`.
3. The orchestrator is quiet. It writes to the developer only when a WP
   escalates, when a `needs-human` PR waits, when asked for status, when a
   runbook step needs the developer, and in one last message.
4. To stop, tell the orchestrator to stop. Open PRs stay open.

**Cloud sessions:** a cloud session may push only to its assigned branch.
Give the orchestrator permission to push `wp/*`, `docs/*`, and `fix/*`
branches at the start, or run it locally. A story-first epic needs `epic/*`
and `test/*` too.

**Rate limits:** an agent that stops with HTTP 429 did not fail its WP. Set
the WP back to `status:ready`, and restart it after the limit resets.

**Worktrees:** a branch that one worktree has checked out cannot be checked
out in another. A fix round that starts a new agent works on a detached
`HEAD` from `origin/<branch>` and pushes with `HEAD:<branch>`.

---

## 8. Story-first epics

A story-first epic builds one feature set on its own branch. Stories come
first, then contracts, then tests, then code. The developer approves each of
the first three steps. A project that does not need this skips the section:
its settings (`epic_protected`, `testgate_file`, `testgate_skip`,
`testgate_env`) default to nothing, and no rule of it runs.

### 8.1 IDs and names

1. An epic has a name of letters, such as `Mod`. Its slug is the name in
   lower case: `mod`.
2. A WP of the epic has the ID `<Epic>-N`, for example `Mod-8`. The issue
   title is `[<ID>] <title>`. The PR title is the same.
3. The epic branch is `epic/<slug>`, for example `epic/mod`. A WP branch is
   `wp/<slug>-<n>-<short-slug>`. A test-author branch is
   `test/<slug>-<n>-<short-slug>`.
4. A WP of the epic takes `epic/<slug>` as its base branch, where `<slug>`
   is its ID prefix in lower case. A WP with another ID (`WP-N`) targets
   `main`, so the rest of the project goes on while the epic runs.
5. A test WP carries the label `test-wp`. The title does not decide: a
   title that holds the word "test" is not a test WP.

### 8.2 Order of work

1. **Stories.** The developer writes or approves the stories: the behavior
   of the feature, as examples that a test can follow. Gherkin files are one
   form. `needs-human`.
2. **Contracts.** The types, the interfaces, and the constructors that the
   tests call. A constructor body may fail with "not implemented".
   `needs-human`.
3. **Tests.** The test-author writes them from the stories, against the
   contracts. The WP has the label `test-wp`. `needs-human`.
4. **Implementation.** Implementers write code to pass the tests.
5. **Wiring, QA, and the merge to `main`.** The issues of the epic say which
   of these need the developer.

Tests come after contracts so that they compile, and before code so that the
code cannot shape them. The orchestrator starts a `test-author` agent (opus)
for a `test-wp` WP, and an `implementer` for every other WP
(`orchestrate-next.py` prints the agent).

### 8.3 The test gate

All tests exist before the code. Without a gate, every test fails until its
WP merges, and CI on the epic branch stays red. The gate is a list of WP
IDs. The format, the helper, and an example are in
[`testgate.md`](testgate.md).

1. The file of the `testgate_file` setting lists the WP IDs whose tests run.
2. Each test from the test-author calls the gate first, with the ID of the
   WP that makes it pass.
3. A gated test that is not enabled is skipped. Its skip message starts with
   the `testgate_skip` text, and the guard lets that skip pass (section
   8.4). A missing gate file fails the test. It does not skip it.
4. The implementer adds its own ID to the gate file in the PR that makes the
   tests pass. That PR may not add any other ID.
5. **Every test passes before the epic merges.** The variable of the
   `testgate_env` setting opens every gate. Your CI sets it to `1` on every
   run except a PR into an epic branch and a push to one. The local CI
   runner does the same. In strict mode every gate is open, so every gated
   test runs. The PR from `epic/<slug>` into `main` therefore fails while
   any test of the epic fails, whatever the gate file says.

### 8.4 Protected paths

On a PR into an `epic/*` branch, only a `test/*` branch may change a path
that the `epic_protected` setting matches. List there the stories, the
tests, the gate helper, and the CI and agent files. For example:
`^features/`, `^tests/`, `^src/testgate\.py$`, `^\.github/`, `^\.claude/`.

The CI job `protected-paths` runs `scripts/agentic/pr-guard.py` from the base
commit, so a PR cannot change the guard that checks it. Two of its rules
belong to epics (1 and 2 below). Two others change when the epic settings
are set (3 and 4). The rules that hold on every PR (owned files, test
skips, contract files) are in the docstring of the script.

1. **epic.** A PR into an epic branch from a branch that does not start with
   `test/` changes no protected path.
2. **testgate.** A WP PR adds to the gate file only the WP ID of its title,
   and removes no ID, unless the issue body names that ID (section 8.3,
   rule 4).
3. **owned.** A path of `epic_protected` counts as a test file: a WP PR
   changes it only when the issue's **Owned files** lists it.
4. **skip.** The gate's own skip (a line that holds the `testgate_skip`
   text) is not a test skip.

A PR that closes no WP issue skips rule 2. A PR from an epic branch into
`main` skips every rule: each of its commits passed the guard on its PR into
the epic, and the developer merges the epic (8.6). The docstring of
`scripts/agentic/pr-guard.py` gives the details.

If an implementer finds a test that contradicts an approved story or a
merged contract, it stops. It returns a **test change request**: the test,
the story or contract, and the reason. The orchestrator checks the claim. If
it holds, it starts a test-author with the request, on the issue of the test
WP that wrote the test (reopen the issue if it is closed). The developer
approves the test PR. If the claim does not hold, the orchestrator says why
in a comment on the implementer's issue, and the implementer goes on.

### 8.5 Epic branch upkeep

1. The orchestrator creates `epic/<slug>` from `main` when the first WP of
   the epic starts.
2. WP and test PRs merge into the epic branch by squash, so each WP is one
   commit there. `after-merge.py` closes the WP issue by hand, because
   GitHub closes an issue only on a merge into the default branch.
3. To take in new commits from `main`, the orchestrator rebases the epic
   branch onto `main` and pushes with `--force-with-lease`. It does this
   only when no PR into the epic branch is open, because a rebase moves
   their base. This is the only branch that the orchestrator may force-push.

### 8.6 Merge to `main`

1. One PR from `epic/<slug>` to `main`, titled `[<Epic>] Merge epic/<slug>`.
   `needs-human`. Its CI runs in strict mode (8.3, rule 5).
2. The developer merges it with **rebase and merge**. Each WP commit lands
   on `main` with no merge commit. The repository settings must allow
   rebase merging.
3. The orchestrator never merges it: `merge-gate.py --merge` refuses.

---

## 9. Process improvement

Three loops improve the process itself. Each loop ends in a rule that an
agent reads at start, or in a script that checks the rule. A rule in prose
can fail. A script cannot forget. So a rule that fails twice becomes a
script or a gate.

### 9.1 Corrections become rules

A **correction** is a message from the developer that says the
orchestrator did something wrong, or that it must act otherwise from now
on. An answer to an escalation is a decision, not a correction, unless it
says "always" or "never".

1. The orchestrator follows the correction at once, for the rest of the run.
2. At the end of the run, it opens one docs PR for all corrections of the
   run, on the branch `docs/corrections-<YYYY-MM-DD>`. For each correction
   the PR does two things:
   1. It writes the rule in the file that governs the behavior: the
      runbook, this document, an agent definition, or a script docstring.
      The rule is one numbered item in the style of the file.
   2. It adds one row to [`corrections.md`](corrections.md).
3. Before it writes a rule, it searches `corrections.md` for the same
   topic. When a row exists, the rule failed. The new row names the old row
   in "Repeat of", and the PR body proposes a check by a script or a gate in
   place of more prose.
4. The PR is the orchestrator's own (section 2): one fresh reviewer, and the
   developer merges it. The last message of the run names the PR.

### 9.2 The decision log

The orchestrator makes many decisions without the developer. Each one
leaves a comment on its issue or PR. The first line of the comment has one
of these forms:

| First line | Decision |
| ---------- | -------- |
| `Scope granted: <file>. <reason>` | A scope grant (section 6.4) |
| `Scope denied: <file>. <reason>` | A scope denial (section 6.4) |
| `needs-L2 added: <source>: <reason>.` | A label addition (section 4.4.1) |
| `Orchestrator note: <text>` | A note to an implementer, or a reconciliation (section 4.7) |
| `Decision: <kind>. <what and why>` | Every other decision |

The kinds of `Decision:` are:

1. `relabel`: a change of a `model:` or `effort:` label (section 4.8).
2. `fix-round`: an L2 fix round with no escalation (section 4.5, rule 2).
3. `issue-text`: an edit of an issue's goal, criteria, or owned files
   that is not a scope grant.
4. `merge`: a merge with a note, for example a `not-run` or `base-red` job
   of the local CI (section 4.10), or a merge of `main` into a PR.
5. `retry`: a restart of a failed agent (runbook section 2.2.4).
6. `other`: a choice that no rule of this document made for the
   orchestrator. Write the rule that was missing.

`scripts/agentic/decisions.py --since DATE` lists these comments by kind.
Each `/scrum` meeting reviews them: the standup gives the counts
(`--summary`), and the developer names the decisions they disagree with.
Each disagreement becomes a rule as in section 9.1, with "decisions review"
as the source, in one docs PR at the end of the meeting. `/decisions` runs
the same review alone, between meetings.

### 9.3 The coach

The coach reads how the orchestrator worked, not what it built. It is the
agent [`.claude/agents/coach.md`](../../.claude/agents/coach.md), on sonnet.

1. At the end of each run that started at least one WP, the orchestrator
   writes a digest of its own transcript with
   `scripts/agentic/transcript-digest.py --latest`, in the scratchpad. It starts the
   coach with the prompt `Coach the run since <start>. Digest: <path>.` and
   waits for it. The argument `nocoach` of `/orchestrate` skips this step.
2. The developer can also run `/coach` at any time. It does the same for
   the newest transcript, or for a transcript file that the developer
   names.
3. The coach reads the digest, `corrections.md`, the decisions and the
   review lines of the run (`scripts/agentic/decisions.py`,
   `scripts/agentic/review-layers.py`), and the runbook. It looks for: retries and
   failed tool calls, repeated commands, long gaps, messages that broke the
   quiet rule, steps that a script could do, decisions that no rule covered,
   and corrections that repeat.
4. It opens one issue `[QI] Coach: run of <YYYY-MM-DD>` with the label `QI`.
   The issue holds at most five proposals, most valuable first. Each
   proposal gives the evidence (a line of the digest, a link), the change
   (a file and its new text, or a script), and the expected effect. A run
   with nothing to improve gets no issue.
5. The coach changes no file and starts no agent. `/scrum` can turn a
   proposal into a WP. An accepted proposal that is a rule gets a row in
   `corrections.md` with "coach" as the source.

### 9.4 Changing a reviewer

The reviewer agents decide what merges. A change to one needs evidence.
[`review-eval.md`](review-eval.md) gives the method: a score on past PR heads
with a known defect.

1. A PR that changes `.claude/agents/pr-reviewer.md` or
   `pr-reviewer-l2.md` gives two scores in its "Checks" section: the totals
   of the eval for the file on `main`, and for the file in the PR.
2. Keep the change only when the score does not drop: no fewer defects
   hit, and no more false blocks. A drop needs a stated reason, and the
   developer decides.
3. The rule starts when `docs/agentic/review-eval-cases.json` holds cases.
   Until then the PR says "no eval cases".
4. A blocking finding that proved real, and a defect that merged past a
   review, are candidate cases (`review-eval.md`, section 4). A docs PR adds
   them.

---

## 10. Adversarial audit

An audit reads the whole code base at one commit, between waves. It finds
what the PR reviews cannot see: defects that cross WPs, attack chains,
drift between two parts, and tests that pass when the code fails. The full
rules sit in [`adversarial-review.md`](adversarial-review.md).

1. The developer runs `/audit <name>` between waves, on opus (4.9). The audit
   needs a frozen `main`: no open WP PR and no running implementer. The lead
   checks that first, then opens the freeze with `audit.py freeze open
   <name>`: an open issue with the label `audit:freeze`. While it stays open,
   `merge-gate.py` fails every PR (gate 6), `scrum.py snapshot` shows it, and
   `orchestrate-next.py` starts no WP. The lead lifts it after the
   developer's decisions on the findings, and opens it again for each
   re-attack round. A script cannot stop a person who merges on github.com.
2. Lens auditors attack the tag `audit/<name>`, one lens each. The lenses sit
   in [`audit-lenses.md`](audit-lenses.md). Your project edits that file, and
   `scripts/agentic/audit.py lenses` checks it.
3. A verifier on the other model tries to disprove each finding. Only
   findings that survive become issues.
4. The developer decides on each finding: fix, accept, or defer. A fix is a
   WP with the label `audit:fix`. Its PR adds the finding's reproduction as a
   regression test, and L2 checks it (item 9 of its definition).
5. The audit ends with a report PR (`docs/audits/<name>.md`) that the
   developer merges, and an exit gate (section 9 of the review document).
