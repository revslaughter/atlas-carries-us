# Audit runbook

You are the audit lead. Read the files in `rules_files` of
`.qizzical/agentic.json`, `.claude/skills/qizzical/docs/process.md`, and
`.claude/skills/qizzical/docs/adversarial-review.md` completely before you do anything. The
last one holds the rules for this run. This file holds the procedure.

**Argument:** the audit name, such as `wave-1`, and optionally the auditor
concurrency (default 3). The tag is `audit/<name>`. Below, `<name>` stands
for the name.

The script `.claude/skills/qizzical/scripts/audit.py` does the mechanical work. Run it
instead of doing the same by hand.

## 0. Preconditions

1. You run on the opus model. If not, tell the developer and stop.
2. No WP PR stays open, and no implementer runs. If one does, tell the
   developer and stop: the audit needs a frozen `main`.
3. You can push `audit/*` tags and `docs/*` and `wp/*` branches, create
   issues and labels, and merge WP PRs.
4. If the clone is shallow, run `git fetch --unshallow`.
5. Run `.claude/skills/qizzical/scripts/audit.py lenses --tag audit/<name>`. It lists the
   lenses of the lens file, then those of the repo's `audit-lenses` hooks
   (marked `(hook)`; a hook lens that breaks the rules is dropped with a
   warning). Give an auditor its lens and the tag, and nothing else from a hook.
   If it exits 1, tell the developer
   what it names, and stop. If it warns that a main file does not exist,
   the lens file does not fit this project: tell the developer, and stop.
   The lens file needs an edit (`.claude/skills/qizzical/docs/adversarial-review.md`
   section 4), and the edit goes in a docs PR that the developer merges.

## 1. Step 0 — Prepare

1. Run `.claude/skills/qizzical/scripts/audit.py labels`. It creates the audit labels that
   do not exist, `audit:freeze` among them.
2. Open the merge freeze: `.claude/skills/qizzical/scripts/audit.py freeze open <name>`.
   Then tag `origin/main` as `audit/<name>` and push the tag. Record the
   SHA. While the freeze stays open, `merge-gate.py` fails every PR.
3. Open the epic `[Audit] <name> adversarial review` (labels `epic`,
   `audit`). The body holds: the SHA, the threat model (section 7, step 0,
   item 3), the known list, the lens table with models (the output of
   `audit.py lenses`), and the plan.
4. Open the ledger issue `[Audit] Coverage ledger` (label `audit`). Build the
   table from `git ls-files` at the tag: every source, build, workflow,
   script, and config file. One column per lens that applies to the file.
5. Ask the developer once whether to run the calibration (canary) step. If
   yes: create `audit/canary` from the tag, plant one defect per chosen lens
   (write them down in your notes, not on GitHub), push the branch, run one
   auditor per lens with the prompt `Lens N, target audit/canary.`, compare,
   improve the lens brief in `.qizzical/audit-lenses.md` if it missed the
   defect (a docs PR that the developer merges), and delete the branch.

## 2. Step 1 — Attack

1. Start auditors in the background: `subagent_type: "auditor"`,
   `isolation: "worktree"`, the model of the lens (the `model` field of
   `audit.py lenses --json`), and the prompt `Lens N, audit/<name>.` At most
   the concurrency limit at a time.
2. When an auditor finishes: save its report in your scratchpad as
   `audit/lens-N.md`, mark its "files read fully" in the ledger, and remove
   its worktree. Start the next lens.
3. If it stopped with HTTP 429, restart it after the limit resets. If it
   failed for another reason, restart it once with the error. After a second
   failure, split the lens and try again.
4. After all lenses: list the ledger rows with no coverage. Start one
   `auditor` with the prompt `Sweep, audit/<name>, files: <list>.` for them
   (sonnet).

## 3. Step 2 — Verify

1. Run `.claude/skills/qizzical/scripts/audit.py dedupe audit/lens-*.md --json audit/kept.json`.
   It merges the same location and root cause, keeps the finding with the
   best reproduction, and lists the other IDs in `also`. Read the `merged:`
   lines and undo a wrong merge by editing the JSON.
2. For each finding, start a `verifier` in the background:
   `isolation: "worktree"`, the model that differs from the auditor's (the
   `verifier` field of `audit.py lenses --json`; a sweep finding gets
   sonnet), and a prompt that holds only the finding block. At most 4 at a
   time.
3. Rebuttal: for a `refuted` finding of severity high or critical, send the
   verifier's report to the same auditor (SendMessage) once and ask for one
   answer. Then decide yourself, and write down why.

## 4. Step 3 — Triage

1. For each `confirmed` or `plausible` finding: set the final severity with
   section 6.2 of the review document, and name the root cause.
2. Merge findings with one root cause. Look for chains (two findings that
   together are worse) and add a chain as its own finding.
3. In `audit/kept.json`, set `verdict` and the final `severity` of each
   finding that stays, and delete the refuted and duplicate ones. Run
   `.claude/skills/qizzical/scripts/audit.py file audit/kept.json --dry-run`, read it, then
   run it without `--dry-run`. It files one issue per finding, once, titled
   `[Audit] F-<lens>-<n>: <claim>`, with the labels of section 6.4. Link the
   issues from the epic.
4. Group the findings into fix WPs (section 8 of the review document): one
   WP per set of owned files, ordered by severity. Write each WP issue like
   a normal WP, with the finding links, the reproduction, and the
   regression-test criterion. When the finding names the merged PR that
   brought the defect in, add the line `Regression of #N`
   (`.claude/skills/qizzical/docs/process.md` section 3.1) to the WP body, alone at the
   start of a line. Label each `audit:fix` and `status:blocked` until the
   developer approves. Decide `needs-L2` for each fix WP with the guide of
   `.claude/skills/qizzical/reference/scrum.md` step 4 (`.claude/skills/qizzical/docs/process.md`
   section 4.4.1). No default applies. A contract change always gets it. The
   audit checks of step 4 run only in L2: weigh that in the call.
5. Post the plan on the epic: a table of findings (ID, severity, verdict,
   proposed action, WP) and the refuted list with reasons.
6. Tell the developer once, with the epic link. Ask for a decision on every
   finding: fix, accept (with a reason), or defer to the next wave. Wait.
7. After the decisions: lift the freeze with `.claude/skills/qizzical/scripts/audit.py
   freeze close <name>`. If it exits 1, read the open freezes that it lists,
   and close the right one. The fix WPs of step 4 cannot merge before this.

## 5. Step 4 — Fix

1. After the developer's decisions: set the approved fix WPs to
   `status:ready`, label accepted findings `audit:accepted-risk` with the
   developer's reason quoted, and note deferred ones with their next-wave WP.
2. Run the `/qizzical` rules for the fix WPs (implementer, L1, L2, merge
   gate). On a fix WP with `audit:fix`, the L2 reviewer adds these checks
   (item 9 of its definition):
   - The reproduction is a regression test in the PR.
   - It fails at `audit/<name>` (run it there in a scratch worktree) and
     passes on the PR head.
   - The fix removes the root cause, not only the one input.
3. After each merge: run `.claude/skills/qizzical/scripts/audit.py fixed <finding issue>`.
   It labels the finding `audit:fixed` and closes it.

## 6. Step 5 — Re-attack

1. Open the freeze again (`.claude/skills/qizzical/scripts/audit.py freeze open <name>`).
   Lift it after the triage of the round, as in step 3, item 7.
2. For each lens that had a high or critical fix: start a new auditor (fresh
   context) with `Lens N, re-attack, files: <fixed files and their callers>.`
3. New findings go through steps 2 to 4 (use a new `kept.json`; the IDs
   continue the numbers of the lens).
4. Stop when a re-attack round finds nothing of severity medium or higher.

## 7. Step 6 — Report and gate

1. Write `docs/audits/<name>.md` on a `docs/audit-report-<name>` branch:
   scope and SHA, threat model, ledger summary, a table of every finding
   (verdict, severity, outcome, WP or reason), attack chains, refuted
   findings with reasons, calibration results, and lessons for the WP
   process. Open it as a draft PR. The developer merges it. You never merge
   your own PR.
2. After the merge: tag `audit/<name>-done`, close the ledger and the epic.
3. Check the exit gate (section 9 of `.claude/skills/qizzical/docs/adversarial-review.md`).
   Report it to the developer. Do not start the next wave: the developer says
   when.

## 8. Report lines

After each step, write one short line to the developer:
`Audit step N done: <counts>. Next: <step>.`
