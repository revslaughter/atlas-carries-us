# Adversarial audit

This document defines the adversarial audit of the whole code base. It runs
between waves: after the work of one wave has merged, and before the next
wave starts. It extends [`process.md`](process.md). Where this document says
nothing, `process.md` applies.

The runbook is [`.claude/skills/audit/SKILL.md`](../../.claude/skills/audit/SKILL.md)
(`/qizzical audit`). The agents are [`auditor`](../../.claude/agents/auditor.md) and
[`verifier`](../../.claude/agents/verifier.md). The lenses live in
[`audit-lenses.md`](audit-lenses.md), and your project edits them. The
script [`.claude/skills/qizzical/scripts/audit.py`](../../.claude/skills/qizzical/scripts/audit.py) does the
mechanical steps.

**Terms.** A "wave" means a batch of WPs that the project builds before it
audits. The stages of an audit are "steps" (Step 0 to Step 6, section 7).
The audit takes a name, such as `wave-1`, and tags its commit
`audit/<name>`. Below, `<name>` stands for that name.

---

## 1. Why a separate review

The PR reviews (L1 and L2) check one diff against one issue. They cannot see:

1. Defects that cross WP boundaries: a handler that trusts a service that
   trusts a store, while no layer checks.
2. Defects in code that no later PR touched.
3. Attack chains: two low findings that together give a high one.
4. Drift: two WPs that solved the same problem in two different ways.
5. Tests that pass but would also pass if the code were wrong.

The audit reads the whole code base at one commit, with the mindset of an
attacker, and every claim must survive a skeptic.

---

## 2. Principles

1. **One frozen commit.** The audit reads one commit, tagged `audit/<name>`.
   Every finding cites a file and line at that commit.
2. **Attack, then defend.** An auditor tries to break the code. A different
   agent, the verifier, tries to prove the auditor wrong. Only findings that
   survive the verifier go to triage.
3. **Proof or it does not count.** Each finding comes with a reproduction: a
   failing test, a script, or a short program. A finding without a runnable
   reproduction can only reach the verdict `plausible`, and it needs an exact
   line and a concrete input.
4. **Independence.** Each auditor starts with a fresh context and one lens.
   It does not see the other auditors, earlier review comments, or the PR
   history. The verifier sees only the finding, not the auditor's reasoning.
5. **Model diversity.** The verifier runs on a different model than the
   auditor of the same finding, so the two do not share blind spots.
   `audit.py lenses` prints the pair for each lens.
6. **Read-only on `main`.** Auditors and verifiers never push, comment, or
   open PRs. They may write scratch tests in their own worktree to prove a
   claim. Fixes go through the normal WP pipeline.
7. **Every fix carries its proof.** The reproduction becomes a regression
   test in the fix PR.

---

## 3. Roles

| Role | Definition | Model | Context | Writes code | Posts to GitHub |
| ---- | ---------- | ----- | ------- | ----------- | --------------- |
| Audit lead | [`/qizzical audit`](../../.claude/skills/audit/SKILL.md) | opus | Everything | No | Yes: the epic, the ledger, finding issues |
| Auditor | [`auditor.md`](../../.claude/agents/auditor.md) | per lens (section 4) | The code at the tag, the rules files, its lens brief | Scratch tests only, never pushed | No |
| Verifier | [`verifier.md`](../../.claude/agents/verifier.md) | the other model | One finding and the code at the tag | Scratch tests only, never pushed | No |
| Implementer, L1, L2 | unchanged | unchanged | unchanged | unchanged | unchanged |
| Developer | — | — | Everything | Yes | Yes; decides on accepted risks and design changes |

The audit lead is the orchestrator in audit mode. It does not audit code
itself. It schedules, deduplicates, triages, and judges. It runs on opus
(`process.md` section 4.9).

---

## 4. Lenses

Each auditor gets one lens. A lens pairs an attacker's goal with the files
where the attack surface lies, and carries a brief of questions. The table
and the briefs live in [`audit-lenses.md`](audit-lenses.md). The kit ships
six general lenses: security, concurrency and state, error handling and
input, data integrity and drift, operations and supply chain, and test
strength.

Your project edits that file:

1. Add a lens for any risk that is specific to your system (a payment flow,
   a parser, a plugin boundary).
2. Delete a lens that does not apply, and renumber nothing: a gap in the
   numbers does no harm.
3. Replace the main files with your real paths. Replace the questions with
   the ones that fit your stack.
4. Give each lens a model, `sonnet` or `opus`. Use opus for lenses that need
   deep reasoning across layers. Haiku never audits.
5. Run `.claude/skills/qizzical/scripts/audit.py lenses`. It rejects a file with a missing
   brief, an unknown model, or a duplicate number.

The lead may split a lens in two when the file list runs too long for one
context.

---

## 5. The coverage ledger

The ledger is one GitHub issue, `[Audit] Coverage ledger`. It lists every
source file at the tag (code, build files, workflows, scripts), with one
column per lens that applies.

1. The lead builds it in step 0 from `git ls-files`.
2. Each auditor returns the list of files it read fully. The lead marks them.
3. A file that no lens covered after step 1 gets a "sweep" auditor (sonnet,
   all lenses, only those files).
4. The exit gate needs every row covered by at least one lens.

---

## 6. Findings

### 6.1 Format

An auditor writes each finding as one machine-readable block that
`.claude/skills/qizzical/scripts/audit.py` reads. The verifier and the lead use the same
fields. The fence has four backticks and the word `finding`, so a
reproduction may hold three-backtick code. A value continues on the lines
that start with two spaces.

1. Required keys: `id` (`F-<lens>-<n>`), `lens`, `severity` (critical, high,
   medium, low, or info), `location` (`path:line` at the tag), `claim` (one
   line), and `reproduction` (the test or script, inline, and the command
   that runs it).
2. Optional keys: `attack` (the input or steps, and what the attacker
   gains), `result` (the output at the tag that shows the defect),
   `expected` (what the code should do, citing the rules files or a
   contract), `fix_idea` (one or two sentences, not a patch), and `verdict`
   (set by the lead).
3. A sweep auditor writes the lens `sweep` and the ID `F-sweep-<n>`.
4. Proof or it does not count (section 2, rule 3). A finding with no
   reproduction that the auditor ran writes `reproduction: none` and the
   reason, and gives the exact line and a concrete input in `attack`. Its
   verdict can reach `plausible` at most (section 6.3).

`````
````finding
id: F-3-1
lens: 3
severity: high
location: src/handler/post.py:40
claim: the list route does not cap the page size
reproduction: |
  python3 -m unittest tests.test_post.ListPageSizeCap
  (the test sends limit=1000000 and expects 400)
attack: one request asks for every row
expected: the route returns 400 above the cap
fix_idea: clamp the limit in the paging helper
````
`````

`audit.py file` renders each block as an issue: the heading
`### F-<lens>-<n>: <claim>`, one line for each field that the block holds,
and the reproduction. The script has six commands:

1. `audit.py lenses` checks the lens file, adds the lenses of the repo's
   `audit-lenses` hooks (`hooks.md`), and prints each lens with its auditor
   and verifier model.
2. `audit.py labels` creates the audit labels that do not exist yet.
3. `audit.py dedupe REPORTS... [--json OUT]` merges findings with one
   location and root cause.
4. `audit.py file FILES... [--dry-run]` files one issue per finding, once.
5. `audit.py fixed ISSUE...` labels a finding `audit:fixed` and closes it.
6. `audit.py freeze open|close NAME` and `audit.py freeze status` hold the
   merge freeze (section 7, step 0). `open` files the issue once. `close`
   exits 1 when no open freeze has that name.

### 6.2 Severity

Edit this table for your project.

| Severity | Meaning |
| -------- | ------- |
| critical | Account takeover, authorization bypass for any user, data loss, remote code execution, a secret in the image or the repository |
| high | Authorization bypass in a narrow case, a crash or hang from one request, a lost update under normal load, internal text in a client error that shows secrets or structure |
| medium | A wrong status code that breaks the API contract, a false conflict under load, a missing limit that allows abuse, a test gap that hides a real defect |
| low | Hardening, a misleading comment or doc, a small inconsistency between two implementations |
| info | An observation; no change needed |

### 6.3 Verifier verdicts

| Verdict | Meaning |
| ------- | ------- |
| `confirmed` | The verifier ran the reproduction at the tag and saw the defect |
| `plausible` | No runnable reproduction, but the verifier found no guard that stops the attack |
| `refuted` | The verifier shows why the attack fails (a guard, a contract that allows it, a wrong assumption), with evidence |
| `duplicate` | Set by the lead: the same root cause as another finding |

The verifier may also change the severity, with a reason.

**One rebuttal.** For a `refuted` finding with severity high or critical, the
lead sends the refutation back to the auditor once. The auditor may answer
once. Then the lead decides. There is no second round.

### 6.4 Labels

`.claude/skills/qizzical/scripts/audit.py labels` creates them.

| Label | Meaning |
| ----- | ------- |
| `audit` | An audit issue (the epic, the ledger, or a finding) |
| `audit:lens-N`, `audit:lens-sweep` | The lens that found it |
| `sev:critical`, `sev:high`, `sev:medium`, `sev:low` | The judged severity |
| `audit:confirmed`, `audit:plausible` | The verifier verdict |
| `audit:accepted-risk` | The developer accepted it; the reason sits in the issue |
| `audit:fixed` | The fix WP merged with the regression test |
| `audit:fix` | A fix WP: its PR gets the extra L2 checks (section 7, step 4) |
| `audit:freeze` | The merge freeze of an audit: the issue stays open while no WP may merge (step 0) |

Refuted and duplicate findings do not become issues. The final report lists
them with the reason.

---

## 7. Workflow

```
0 Prepare ─► 1 Attack ─► 2 Verify ─► 3 Triage ─► 4 Fix ─► 5 Re-attack ─► 6 Report and gate
```

### Step 0 — Prepare (lead)

1. Check that no WP PR stays open and no implementer runs. Open the merge
   freeze (`audit.py freeze open <name>`), then tag the commit: `audit/<name>`
   on `main`. No WP merges during steps 1 to 3. The freeze consists of an open
   issue `[Audit] <name> merge freeze` with the label `audit:freeze`. While
   it stays open, `merge-gate.py` fails every PR (gate 6) and names the
   issue, `scrum.py snapshot` shows it, and `orchestrate-next.py` starts no
   WP. When the gate cannot read the issues, it merges nothing. The freeze
   stops the scripts. It does not stop a person who merges on github.com.
   Open it before the tag, so that no merge slips in ahead of the tag.
2. Run `audit.py lenses` and `audit.py labels`. Open the epic
   `[Audit] <name> adversarial review` and the ledger issue.
3. Write the threat model into the epic: the assets (accounts, roles, data,
   secrets, storage), the actors (anonymous, member, administrator, a
   malicious site in the same browser, a compromised dependency), and the
   trust boundaries (client to server, server to store, CI to registry).
   Edit the lists to fit your system.
4. Write the known list: the known limits that the project documents in the
   repository (a README section, the rules files) and the accepted
   decisions. Auditors read the repository, not issues, so copy a known item
   that lives only in an issue into the docs first. Auditors report a known
   item only when its impact exceeds what the list says.
5. Optional calibration (recommended for the lenses on opus): on a throwaway
   branch `audit/canary`, the lead plants one known defect per lens, runs one
   auditor per lens there, and checks that it finds the defect. If not, the
   lead improves the lens brief before step 1. The canary branch gets
   deleted afterward and never merges.

### Step 1 — Attack (auditors, in parallel)

1. The lead starts one `auditor` per lens, `isolation: "worktree"`, the model
   from the lens table, and the prompt `Lens N, audit/<name>.`
2. Concurrency: at most 3 auditors at a time (they run long and read many
   files). The WP limit does not apply: no implementer runs in this step.
3. Each auditor returns: the findings (section 6.1), the files it read fully,
   and the questions of its lens brief that it could not answer.

### Step 2 — Verify (verifiers)

1. The lead runs `audit.py dedupe` on the reports. It removes exact
   duplicates across lenses (same line, same root cause) and keeps the best
   reproduction.
2. For each remaining finding, the lead starts one `verifier` with the other
   model and a prompt that holds only the finding text (section 6.1).
   Verifiers run in parallel, at most 4 at a time.
3. The rebuttal round (section 6.3) runs here.

### Step 3 — Triage (lead, then developer)

1. The lead judges each `confirmed` and `plausible` finding: the final
   severity, and the root cause. Findings with one root cause merge into one.
2. The lead looks for attack chains: two findings that together are worse.
   A chain becomes its own finding with the higher severity.
3. The lead sets `verdict` and the final `severity` in the JSON that
   `dedupe` wrote, and runs `audit.py file` on it. That files one issue per
   finding with the labels of section 6.4.
4. The lead groups the findings into fix WPs (section 8) and posts the plan
   on the epic.
5. The developer reviews the plan. For each finding the developer can say
   "fix" (default for critical and high), "accept" (with a reason), or "defer
   to the next wave". A design change (for example a new permission or a
   contract change) always needs the developer.
6. After the developer's decisions, the lead lifts the freeze:
   `audit.py freeze close <name>`. The fix WPs of step 4 need it closed. The
   developer may close the issue at any time. An audit that stops early lifts
   the freeze too.

### Step 4 — Fix (normal pipeline)

1. Fix WPs run through the normal loop: implementer, L1, L2, merge gate.
2. Each fix PR must add the finding's reproduction as a regression test, and
   show that the test fails at the tag and passes on the PR head.
3. L2 also checks that the fix removes the root cause, not only the one
   input of the reproduction. These checks run only in L2, so weigh them
   when you decide `needs-L2` for a fix WP (`process.md` section 4.4.1). No
   default applies.
4. After each merge, the lead runs `audit.py fixed <finding issue>`.

### Step 5 — Re-attack (auditors)

1. The lead opens the freeze again (`audit.py freeze open <name>`). Steps 2
   and 3 of the round need a frozen `main` as well.
2. For each lens with a high or critical fix, the lead starts a new auditor
   (fresh context) on the new `main`, limited to the fixed files and their
   callers, with the prompt `Lens N, re-attack, files: <list>.`
3. New findings go through steps 2 to 4 again, and the lead lifts the freeze
   after the triage of the round (step 3, item 6). The loop ends when a
   re-attack finds nothing of severity medium or higher.

### Step 6 — Report and gate (lead)

1. The lead writes `docs/audits/<name>.md`: the scope, the threat model, the
   ledger summary, every finding with its verdict and outcome (fixed,
   accepted, deferred, refuted with reason), the attack chains, and the
   lessons for the WP process.
2. The report is an orchestrator-authored PR. The developer merges it.
3. The lead tags the final commit `audit/<name>-done`.

---

## 8. Fix work packages

1. Fix WPs take the next WP numbers and the label `audit:fix`.
2. Group findings by owned files, so that parallel fix WPs never share a
   file (`process.md` section 5).
3. Order: critical, then high, then medium. Inside one severity, the finding
   with the widest reach first.
4. A fix that needs a contract change follows `process.md` section 6.3.
5. The issue text holds the finding link, the reproduction, and the
   acceptance criterion "the reproduction is a regression test that fails at
   `audit/<name>` and passes after the fix".
6. When the finding names the merged PR that brought the defect in, the WP
   body gets the line `Regression of #N` (`process.md` section 3.1), alone at
   the start of a line.

---

## 9. Exit gate for the next wave

The next wave starts only when all of these hold:

1. The ledger covers every file with at least one lens.
2. Every `critical` and `high` finding has the label `audit:fixed`.
3. Every `medium` finding has `audit:fixed` or `audit:accepted-risk`, or the
   developer deferred it with a WP number in the next wave.
4. The last re-attack found nothing of severity medium or higher.
5. The report PR has merged.
6. No issue with the label `audit:freeze` stays open (`audit.py freeze
   status`).
7. The developer says to start the next wave.

---

## 10. How this differs from a PR review

| | PR review (L1, L2) | Adversarial audit |
| - | ------------------ | ----------------- |
| Unit | One diff | The whole code base at one commit |
| Question | Does this PR meet its issue? | How can an attacker or a bad day break this system? |
| Context | L1: the PR and its issue only | One lens across all layers |
| Evidence | A line in the diff | A runnable reproduction, checked by a second agent |
| Output | A verdict on the PR | Finding issues, fix WPs, a report |
| Who fixes | The same implementer | A new fix WP through the normal pipeline |
