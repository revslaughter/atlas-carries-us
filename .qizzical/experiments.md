# Experiments

One entry for each coach change
(`.claude/skills/qizzical/docs/process.md`, section 9.3).

## lesson-wrong-result

- Change: a `wrong-result` lesson in `.qizzical/lessons.md`.
- Prediction: less than half of the reviewed PRs get a `wrong-result` blocking finding.
- Measure: PRs under `wrong-result` in `qizzical lessons tally --since 2026-12-26`, out of the PRs in `review-layers.py --since 2026-12-26`.
- Baseline: 5 of 6 PRs (#78, #79, #82, #111, #115).
- Decision rule: keep if less than half; else turn its most frequent form into a check and retire the lesson.
- Kill criterion: two reviews call a finding wrong because the lesson asked for a note that nothing needs.
- Review by: 2027-01-23
- Decision: open

## lesson-criterion

- Change: a `criterion` lesson in `.qizzical/lessons.md`.
- Prediction: no PR gets a `criterion` blocking finding.
- Measure: PRs under `criterion` in `qizzical lessons tally --since 2026-12-26`.
- Baseline: 2 of 6 PRs (#78, #115).
- Decision rule: keep if 0 or 1 PR; else make a check and retire the lesson.
- Kill criterion: no PR with an acceptance criterion merges before the review date.
- Review by: 2027-01-23
- Decision: open

## python-safe-path-test

- Change: a test in `cli/src/adapter.rs` that a manifest with `python -m` also has `-P`; the Python manifest gets `-P`.
- Prediction: no review or issue finds that a launcher of `acu` runs a module from the mapped project.
- Measure: `security` findings and issues about the module path since 2026-12-26.
- Baseline: 2 launchers had the defect (PR #82, and #123 on `main`).
- Decision rule: keep if none; if one gets past the test, widen the test.
- Kill criterion: the test fails a manifest that is safe without `-P`.
- Review by: 2027-03-26
- Decision: open

## docker-check-script

- Change: `scripts/check-docker.sh` runs the checks in `acu-toolchain`; `AGENTS.md` names it.
- Prediction: no agent writes its own `docker run` line for `scripts/check.sh`, and none copies the tree to run it.
- Measure: `docker run` lines that name `check.sh` in the agent transcripts of one cycle.
- Baseline: 13 of 16 agents wrote their own line with proxy flags (cycle of 2026-12-29); one failed with `not a git repository`.
- Decision rule: keep if at most 2 agents write their own line; else find what the script lacks and add it.
- Kill criterion: the script fails in an environment where a plain `docker run` passes, and one fix does not repair it.
- Review by: 2027-01-23
- Decision: open

## same-name-probe

- Change: item 5 of "Verify what you build" in `AGENTS.md`: probe two projects that declare the same names.
- Prediction: no adapter or design record PR gets a blocking finding about a name that two projects, source sets or languages declare.
- Measure: such findings on adapter and design record PRs since 2026-12-30, in `review-layers.py`.
- Baseline: 2 of 2 design record PRs (#177: 1 finding, #178: 4 findings over 3 rounds).
- Decision rule: keep if no such finding; else make it a shared fixture that each adapter's `check.sh` maps, and retire the line.
- Kill criterion: two PRs need a written reason to skip the probe.
- Review by: 2027-02-27
- Decision: open
