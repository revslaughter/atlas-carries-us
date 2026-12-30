# Agentic development

How the agents build the project. The rules files (`rules_files` in
`.qizzical/agentic.json`) say *what* to build; this file says *how*. The
mechanics live in the scripts: each script's docstring is the full rule, and
this file only points to it. When this file and a script disagree, the
script wins; fix this file.

---

## 1. Overview

1. Every work package (WP) is one GitHub issue, one branch, and one PR.
2. `.claude/skills/qizzical/scripts/qizzical next` prints every next action. The orchestrator (a cheap
   session, `reference/run.md`) runs each one: it claims the work, then starts
   the agent.
3. Each implementer works alone in its own git worktree.
4. Each PR gets one fresh reviewer per round. The developer takes every
   judgment that no rule settles.
5. A green, approved PR merges through `merge-gate.py`. Then the WPs that it
   unblocked start.
6. Bias to action: an agent that can finish the work does, and says what it
   did. A finding that is not a defect becomes a follow-up issue, not a block.
7. A **cycle** is one pass of qizzical: it starts at its scrum and ends when
   its coach run starts. A WP belongs to the cycle in which it merged
   (`start <= merge time < end`). At the end of a run, `qizzical cycle` stores one
   aggregate row per cycle in the `cycles` table of the store, with rates per
   WP; a lagged measure (escaped defects) is revisable through a new row that
   supersedes the first, and the first value stays. A cycle is not an agent
   run (a row of the `runs` table: one session or turn), and it is not
   `cycle_time` (hours from issue creation to merge, per WP).

---

## 2. Roles

| Role | Definition | Model |
| ---- | ---------- | ----- |
| Orchestrator | `.claude/skills/qizzical/reference/run.md` | sonnet, effort low |
| Implementer | `.claude/agents/implementer.md` | the `model:` label |
| Test-author | `.claude/agents/test-author.md` | opus (section 8) |
| Reviewer | `.claude/agents/pr-reviewer.md` | sonnet; opus for `needs-L2` (layer 2) |
| Delegate | `.claude/agents/delegate-reviewer.md` | opus: the developer's stand-in on `needs-human` (4.6) |
| Coach | `.claude/agents/coach.md` | sonnet |
| Auditor, verifier | `.claude/agents/auditor.md`, `.claude/agents/verifier.md` | section 10 |
| Developer | — | decides escalations (the delegate's included), merges the orchestrator's own PRs |

---

## 3. GitHub conventions

### 3.1 Issues

1. A WP issue is `[WP-NN] <title>` with the sections **Goal**, **Depends
   on**, **Owned files**, **Acceptance criteria**, **Out of scope**.
2. Dependencies are GitHub blocked-by links (`scrum.py links --apply` adds
   the ones the text names).
3. A regression issue holds one line `Regression of #N` per merged PR that
   it repairs (`regressions.py`).

### 3.2 Labels

| Label | Meaning |
| ----- | ------- |
| `wp`, `epic` | A work package; a group of WPs |
| `model:opus/sonnet/haiku`, `effort:low/medium/high` | The implementer's model and effort (4.8); no effort label is `medium` |
| `needs-L2` | The reviewer runs on opus with the layer-2 section (4.4) |
| `needs-human` | The delegate reviews it for the developer, who gets only what it escalates |
| `human-approved` | The developer approved (`qizzical approve` or `decide ... overrule`) |
| `contract` | The PR changes a merged contract (6.3) |
| `test-wp` | The WP writes an epic's tests (section 8) |
| `priority:p0`–`p3`, `icebox` | Set by `/qizzical scrum` only |
| `QI` | How the project is built: coach and follow-up issues |
| `status:blocked/ready/in-progress/in-review/escalated` | The WP state, set by the scripts (`claim`, `scrum.py --fix-status`) |
| `audit`, `audit:*`, `sev:*`, `audit:fix` | Audit issues (section 10) |
| `audit:freeze` | An audit's merge freeze: gate 6 fails every PR while one is open |

### 3.3 Branches and PRs

1. Branch `wp/NN-short-slug` (`docs/<slug>`, `fix/<slug>` for others; epics
   in 8.1). Base `main`, or `epic/<slug>`. PRs never stack.
2. The body follows `pull-requests.md`: the first line is `Closes #<issue>`,
   and no other closing keyword appears.
3. Squash merge.

### 3.4 Machine markers

Agents share one GitHub account, so state is written as comment markers,
always by a script or in a fixed form:

1. A review verdict: `<!-- review:L1|L2|D verdict=approve|changes|escalate -->` (only the delegate, D, escalates) on the
   first line. The latest of each layer counts; a push makes it stale,
   except a merge commit that changes only `deps_files`. An
   escaped marker (`&lt;!--`) fails the gate.
2. A claim: `<!-- claim:review|fix|done|decision|release head=SHA -->`
   (`claim.py`). It stops `next` from starting the same work twice. `done`
   ends a `fix` claim whose round pushed no commit: the layer that asked for
   the changes reviews the same head again.
3. A developer decision: a `decision` claim with `result=fix|overrule` and
   the developer's words quoted (`qizzical decide`).
4. A merge approval: `<!-- approval head=SHA -->` on the first line
   (`qizzical approve`, not `--grant-only`). On that head it answers a
   delegate escalation, and moves the WP out of `status:escalated` unless
   the latest L1 or L2 verdict is `changes`.

---

## 4. Work package lifecycle

```
blocked ──deps merged──► ready ──claim start──► in-progress ──draft PR──► in-review
   review approve ──► mark ready ──► CI green ──► merge gate ──► merged
   review changes ──► fix round (at most 3) ──► escalate ──► developer: fix | overrule
```

### 4.1 Scheduling

`next` starts ready WPs in order (priority, then wave, then number), at most
`limit` implementers at once (concurrency) and `cycle_limit` WPs in one cycle
(volume). It counts both from GitHub: the running ones from the claims, and the
cycle's from the `status:in-progress` labels since the cycle started. An
escalated WP holds no `limit` slot, and counts toward `cycle_limit`.

### 4.2 Implementation

The implementer (`implementer.md`) reads its issue, works in a worktree, runs
the `checks`, opens a **draft** PR, and runs `pr-guard.py --pr N`. CI does not
run on a draft (4.11).

### 4.3 Review

One fresh `pr-reviewer` per round, prompt `Review PR #N.`. It runs the
`checks` itself, because a draft has no CI. It blocks only on defects (the
list in `pr-reviewer.md`, "What blocks"), and files every other finding as
one follow-up issue.

### 4.4 Layer 2

With `needs-L2`, the reviewer runs on opus with `L2 review PR #N.`: it adds
contracts, security, concurrency, cross-WP consistency, the riskiest path, a
contract classification, and a `needs decision: yes|no` mark on each blocking
finding.

#### 4.4.1 Who sets `needs-L2`

The scrum decides per WP (it costs more, so only where risk is real). A
contract change always gets it. During a run, the guard's `contract:` line or
an L1 review that asks for it adds it. Nobody removes it during a run.

### 4.5 Fix rounds

1. A `changes` verdict, or red CI on a ready PR, gives a fix round (`next`
   prints it with its claim).
2. An L2 `changes` with a `needs decision: yes` mark, a second L2 `changes`,
   or 3 fix rounds without a pass gives `escalate`: the developer decides.
   The orchestrator records the answer with `qizzical decide PR fix` (one
   more fix round) or `qizzical decide PR overrule` (merge as it is).
3. A developer remark in chat is recorded with `qizzical remark PR`. The next
   fix round does what it asks. When none is due, `next` starts one.
4. A haiku WP that still gets `changes` after its first round moves to
   sonnet (4.8).

### 4.6 Merge gate

`merge-gate.py <n>` checks on the current head (its docstring is the rule):

0. The PR is open and not a draft.
1. CI is green; or the PR is docs-only; or CI is out of minutes and a local
   run passed (4.10). A `protected-paths` job that failed before the last
   scope grant needs a re-run: `qizzical approve` does it, else `next` prints
   `rerun-guard`.
2. Without `needs-L2`: the latest L1 verdict approves.
3. The latest L2 verdict approves when there is one or the label asks for
   it. A developer overrule passes gates 2 and 3.
4. `needs-human`: the delegate approved on the head, or the developer did.
   `contract`: L2 classed it `contract=additive`, or the delegate or the
   developer approved. The delegate (`delegate-reviewer.md`) reviews after
   the reviewer approves, more deeply than L2: `approve` passes, `changes`
   gives a fix round, `escalate` (only for what it cannot decide) goes to the
   developer.
5. No merge conflict.
6. No audit holds the merge freeze: no open issue has the label
   `audit:freeze` (section 10).

A coach PR (head branch `qi/coach-*`, and a body that closes no issue) gets
no review (9.3). Gates 2 and 3 pass when the developer approved it (the label
`human-approved` or an APPROVED review; the delegate does not count), and fail
without that. Gates 0, 1, 4, 5 and 6 apply as for any PR.

`--merge` squash-merges the full head SHA; `qizzical gate PR --merge` then
runs `after-merge.py`. A PR from `epic/*` into `main` is the developer's
(8.6).

### 4.7 After a merge

`after-merge.py` closes the WP (and its epic), sets `status:ready` on the WPs
it unblocked, lists PRs that now conflict, and posts the token record. After a
contract WP merges, the orchestrator adds an `Orchestrator note` to each open
issue that uses the contract and disagrees with it.

### 4.8 Implementer models

`model:opus` for contracts, concurrency, security and design; `model:sonnet`
otherwise (the `default_model`); `model:haiku` only for a WP whose issue names
every file and change, follows an existing pattern, touches no
auth/concurrency/migration code, and leaves no design choice. A haiku
implementer that returns a model escalation request, or a haiku PR still at
`changes` after one round, moves to sonnet (`claim release|fix --relabel
sonnet`). Haiku never reviews, coaches, or writes epic tests.

### 4.9 Orchestrator model

Sonnet at effort low (`claude --model sonnet --effort low`). Opus works the
same. The audit runs on opus only.

### 4.10 CI cannot run

When GitHub Actions has no minutes, open one `[ops]` issue with the label
`ci:billing`, run `local-ci.py <PR> --out RESULT.json`, and pass it to
`merge-gate.py --local-ci`. Never re-run CI, push empty commits, or reopen
PRs. The jobs are the `ci_jobs` setting; `local-ci.py`'s docstring and
`config.py` give every key.

### 4.11 CI minutes

Drafts run no CI; jobs filter by path; every job has a timeout.

---

## 5. Parallelism

Contracts merge first. No two open WPs own the same file (`l2-precheck.py`
reports overlap). Layers test against stubs. Start narrow.

---

## 6. Conflicts and changes

### 6.1 Merge conflicts

Merge `main` into the PR branch; never rebase or force-push a WP branch. A
conflict in owned code goes back to the implementer.

### 6.2 Dependency files

A conflict in a `deps_files` file is expected. It goes to the implementer like
any other. A merge of `main` that resolves only `deps_files` keeps the review
verdict (3.4).

### 6.3 Contract changes

A merged contract (the `contract` setting) is frozen. An implementer that
needs a change stops and returns a contract change request; it goes to the
developer, who opens `[WP-NNa] Contract change: ...` with `contract` and
`needs-L2`. An `additive` L2 classification with approve and green CI passes
the gate alone; `breaking` needs the developer.

### 6.4 Scope

The Owned files list is a plan. An implementer may change another file when
it lists it under `## Extra files` in the PR body with a reason; the reviewer
judges it. Only a file the guard holds needs a scope request first: an
existing test (a new test file is fine), a `protected` file, a contract, or a
rules file. The developer grants it with `qizzical approve ... --paths`.

---

## 7. Running the system

Start the session on sonnet at effort low and run `/qizzical`. The
orchestrator stays quiet and writes one message at the end. A cloud session
needs push rights to `wp/*`, `docs/*`, `fix/*` (and `epic/*`, `test/*` for
epics). An agent stopped by HTTP 429 did not fail: `claim release` it and
restart after the limit resets.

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

The CI job `protected-paths` runs `.claude/skills/qizzical/scripts/pr-guard.py` from the base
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
   changes it only when the issue's **Owned files** lists it. On a PR into
   `main`, a new test file is free (section 6.4).
4. **skip.** The gate's own skip (a line that holds the `testgate_skip`
   text) is not a test skip.

A PR that closes no WP issue skips rule 2. A PR from an epic branch into
`main` skips every rule: each of its commits passed the guard on its PR into
the epic, and the developer merges the epic (8.6). The docstring of
`.claude/skills/qizzical/scripts/pr-guard.py` gives the details.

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

Each loop ends in a change, not a note. A rule that fails twice becomes a
script or a gate. Every rule should name when it retires; delete a rule that
no run triggered for a month.

Scripts grow the same way. The docstring of each new script has a line
`Caller:` (what runs it: a step of a runbook, another script, CI) and a line
`Remove:` (a date, and what keeps it past that date). `test_script_headers.py`
checks both. The coach of qizzical itself removes a script when its date has
passed, or when nothing called it for a month. A fallback, such as
`local-ci.py`, can stay unused: its `Remove:` line says so.

### 9.1 Corrections

A developer message that says the orchestrator did something wrong is a
correction. The orchestrator follows it at once. At the end of the run it
opens one docs PR that adds a row to `.qizzical/corrections.md` and writes
the rule where it belongs: a rule about this repository goes in its rules
file (outside the qizzical section) or its settings; a rule about qizzical
itself goes in the PR body under `## For qizzical`, for the developer to
carry upstream, unless the repository is qizzical. A repeat of a row
proposes a check or a script.

### 9.2 Decision log

Decisions are machine markers (3.4) and `Decision: <kind>. <why>` comments
(`decisions.py --since DATE` lists them). `/qizzical scrum` and
`/qizzical decisions` review them with the developer.

### 9.3 The coach

At the end of a run the coach (`coach.md`) reads what the run met in the
code base: review findings, fix rounds, CI failures, decisions, corrections.
It opens at most one `[QI] Coach` PR with up to three small changes to the
repository (checks, tests, lint rules, settings, the rules file, lessons),
each with its evidence and effect.

No agent reviews a coach PR, and `next` prints only `needs-human` for it: the
developer merges or closes it. To merge it through the gate, the developer's
approval is recorded first with `qizzical approve` (4.6). It closes no issue,
so `after-merge.py` prints `wp-issue nothing`. The branch name `qi/coach-*` and
a body with no closing keyword mark it.

Lessons (`.qizzical/lessons.md`, `lessons.py`) carry what reviews keep
finding back to the agents. Reviewers tag each blocking finding with a
category (`[blocking:missing-test]`). A category in two or more PRs becomes
a lesson; implementers read the lessons before they start, and reviewers
check each PR against them. A lesson that the defect outlives becomes a
check, and a `Checked:` line keeps `tally` from asking for it again; a lesson
with no new finding expires after 90 days. At most 15. The developer merges or closes it: the loop ends in
a decision, not a backlog.

Each coach change is an experiment. The coach writes one entry per change in
`.qizzical/experiments.md`: `## <exp id>` and the lines Change, Prediction,
Measure, Baseline, Decision rule, Kill criterion, Review by (date) and
Decision. The PR body repeats the prediction, measure and kill criterion.
`experiments.py list|due|check` reads the ledger.

The review of experiments is the Control step and the stop condition against
process growth. The coach starts each cycle with `experiments.py due`: for
each open experiment past its Review by date it keeps or retires the change
and says which. A retirement deletes the check or line, and counts against
the cap of three changes. Rules enter only with a way out.

QI is about the code base, not the tool that builds it. In a host repository
the coach never edits `.claude/skills/qizzical/` or `.claude/agents/` (the
install owns them); it lists findings about qizzical under `## For qizzical`.
In the qizzical repository itself the process is the code base, and the
coach may change `skill/`.

---

## 10. Adversarial audit

An audit reads the whole code base at one commit, between waves. It finds
what the PR reviews cannot see: defects that cross WPs, attack chains,
drift between two parts, and tests that pass when the code fails. The full
rules sit in [`adversarial-review.md`](adversarial-review.md).

1. The developer runs `/qizzical audit <name>` between waves, on opus (4.9). The audit
   needs a frozen `main`: no open WP PR and no running implementer. The lead
   checks that first, then opens the freeze with `audit.py freeze open
   <name>`: an open issue with the label `audit:freeze`. While it stays open,
   `merge-gate.py` fails every PR (gate 6), `scrum.py snapshot` shows it, and
   `orchestrate-next.py` starts no WP. The lead lifts it after the
   developer's decisions on the findings, and opens it again for each
   re-attack round. A script cannot stop a person who merges on github.com.
2. Lens auditors attack the tag `audit/<name>`, one lens each. The lenses sit
   in [`audit-lenses.md`](audit-lenses.md). Your project edits that file, and
   `.claude/skills/qizzical/scripts/audit.py lenses` checks it.
3. A verifier on the other model tries to disprove each finding. Only
   findings that survive become issues.
4. The developer decides on each finding: fix, accept, or defer. A fix is a
   WP with the label `audit:fix`. Its PR adds the finding's reproduction as a
   regression test, and L2 checks it (item 9 of its definition).
5. The audit ends with a report PR (`docs/audits/<name>.md`) that the
   developer merges, and an exit gate (section 9 of the review document).
