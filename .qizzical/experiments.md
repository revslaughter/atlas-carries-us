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
