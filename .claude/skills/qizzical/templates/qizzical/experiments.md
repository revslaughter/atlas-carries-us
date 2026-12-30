# Experiments

One entry per coach change (`.claude/skills/qizzical/docs/process.md`,
section 9.3). The coach writes an entry with each change and, at the start of
each cycle, keeps or retires each entry past its Review by date
(`experiments.py due`). Retiring deletes the check or line that the change
added. `experiments.py check` validates this file.

An entry is due from the day after its Review by date: on the date itself it is
not due yet.

Entry form:

    ## <exp id>
    - Change: <what the PR changed>
    - Prediction: <what gets better, by how much>
    - Measure: <the number that shows it>
    - Baseline: <its value now>
    - Decision rule: <what result means keep>
    - Kill criterion: <what result means retire>
    - Review by: YYYY-MM-DD
    - Decision: open
