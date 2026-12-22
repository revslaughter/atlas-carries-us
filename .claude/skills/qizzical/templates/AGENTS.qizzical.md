<!-- Paste this section into AGENTS.md (or CLAUDE.md), then delete this file. -->

## How agents build this project

Each work package (WP) is one GitHub issue, one branch, and one PR. The
rules are in `.claude/skills/qizzical/docs/process.md`. The settings are in
`.qizzical/agentic.json`.

1. To run the build, start Claude Code in the repo on the cheapest model at low
   effort, then run `/qizzical`. It asks what to do, and offers a scrum first.
2. Before any push, run each command of the `checks` setting.
3. PRs follow `.claude/skills/qizzical/docs/pull-requests.md`. A PR that closes an issue
   leads with `Closes #N`, and uses no other closing keyword.
4. GitHub holds the state. `.claude/skills/qizzical/scripts/scrum.py snapshot` prints it.
   This file holds no status.
5. Each correction of the orchestrator becomes a rule once, with a row in
   `.qizzical/corrections.md`. Each `/qizzical scrum` reviews the orchestrator's
   own decisions (`/qizzical decisions` between meetings). The coach reads each run and opens one `QI`
   issue with proposals.
6. Before you merge a change to a reviewer agent, run the reviewer eval
   (`.claude/skills/qizzical/docs/review-eval.md`) and give both scores in the PR.
   The rule starts when `.qizzical/review-eval-cases.json` holds 5 cases;
   until then the PR says "no eval cases" and nothing blocks on it.
7. In a story-first epic (`.claude/skills/qizzical/docs/process.md` section 8), the tests
   are the spec. Do not change a protected path (`epic_protected`). When
   your tests pass, add your own WP ID, and no other, to the test gate
   file (`.claude/skills/qizzical/docs/testgate.md`).
8. The adversarial audit (`/qizzical audit`, `.claude/skills/qizzical/docs/adversarial-review.md`)
   runs between waves, on opus, on a frozen `main`. Auditors and verifiers
   never push, comment, or open a PR. While an audit holds the merge freeze
   (an open issue with the label `audit:freeze`), merge nothing: the merge
   gate fails. Edit `.qizzical/audit-lenses.md` to fit the project before
   the first audit.
