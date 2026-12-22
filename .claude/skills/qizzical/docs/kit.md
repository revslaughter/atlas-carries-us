# Orchestrate kit

A kit for Claude Code that builds a project from GitHub issues with parallel
agents. One orchestrator session plans nothing and writes almost no code. It
starts implementers, starts one fresh reviewer for each pull request, and
merges when scripted gates pass. You talk only to the orchestrator, and it
talks to you only when a decision is yours.

This kit is a general version of a process that built one real project. It
lives here, in a lab repository, until it is good enough to stand alone.

## What it gives you

1. **Work packages.** Each WP is one issue, one branch, and one PR. An issue
   names its owned files and its acceptance criteria.
2. **An orchestrator runbook** (`/qizzical`). It schedules ready WPs,
   starts implementers in worktrees, starts one reviewer for each round, and
   merges. It stays quiet.
3. **Two review layers.** A layer-1 reviewer (sonnet) sees only the PR and
   its issue. A layer-2 reviewer (opus) runs on risky WPs only, by the label
   `needs-L2`. Verdicts are PR comments with a machine marker.
4. **Gates in scripts, not in judgment.** `pr-guard.py` checks owned files,
   test skips, contract files, and (for epics) protected paths and the test
   gate file. `merge-gate.py` checks CI, verdicts,
   approvals, and conflicts. `orchestrate-next.py` prints the next actions.
5. **A backlog meeting** (`/qizzical scrum`). It ranks issues, turns them into WPs,
   and applies the plan in one batch.
6. **Three loops that improve the process:**
   1. Each correction from the developer becomes a rule once, with a row in
      a ledger. A correction that comes back means the rule failed, and the
      fix is a script.
   2. Each `/qizzical scrum` meeting lists what the orchestrator decided alone since
      the last one. Each disagreement becomes a rule. `/qizzical decisions` does the
      same between meetings.
   3. A coach agent reads each run's transcript and opens one issue with at
      most five proposals.
7. **A local CI run.** When GitHub Actions cannot run, `local-ci.py` runs
   the jobs of your CI on your machine, and the merge gate reads the result.
8. **A token record.** After each merge, the tokens and fix rounds of the WP
   go on its issue, and `token-report.py summary` prices them. You get a
   before and after figure for each change to the process.
9. **A reviewer eval.** `review-eval.py` scores a reviewer on past PR heads
   with a known defect, so a change to a reviewer needs evidence. You
   collect the cases from your own blocked reviews.
10. **Story-first epics.** For a feature set that needs approved tests
    before code: stories, then contracts, then tests by a `test-author`
    agent, then code, on an `epic/<slug>` branch. A test gate keeps CI green
    until each WP enables its own tests. It is off until you set the epic
    keys.
11. **An adversarial audit** (`/qizzical audit`). Between waves, lens auditors attack
    a frozen tag, skeptical verifiers on another model try to disprove each
    finding, and the real findings become fix WPs with regression tests. You
    edit the lens table for your project. An open issue with the label
    `audit:freeze` holds the merge freeze: `merge-gate.py` fails every PR
    while it stays open.

## Install

The kit is a folder of files to copy into a repository. It needs `python3`
(3.9 or later), `git`, an authenticated `gh`, and Claude Code.

1. Copy the template into the root of the target repository. Do not
   overwrite files that exist:

   ```
   cp -rn orchestrate-kit/template/. /path/to/repo/
   ```

2. Paste `AGENTS.agentic.md` into the repository's `AGENTS.md` or
   `CLAUDE.md`. Delete `AGENTS.agentic.md`.
3. Add the line of `.gitignore.agentic` to `.gitignore`. Delete the file.
4. Edit `.qizzical/agentic.json` (see "Settings").
5. Merge `.github/workflows/agentic.yml` into the CI workflow, or keep it.
6. Create the labels: `.claude/skills/qizzical/scripts/scrum.py labels`.
7. Run the tests: `python3 -B -m unittest discover -s scripts/agentic -p 'test_*.py'`.

## Settings

`.qizzical/agentic.json` holds the project settings. `.claude/skills/qizzical/scripts/config.py`
documents each key and its default. The keys that most projects set:

| Key | Example | Use |
| --- | ------- | --- |
| `checks` | `["npm ci", "npm test"]` | The commands that an implementer and a reviewer run |
| `contract` | `["^src/contracts/"]` | The files that only a `contract` issue may change |
| `deps_files` | `["package-lock.json"]` | Conflicts the orchestrator may resolve itself |
| `rules_files` | `["AGENTS.md", "docs/design.md"]` | The files every agent reads at start |
| `limit`, `run_limit` | `2`, `4` | Implementers at once, and WPs in one run |
| `ci_jobs` | `{"test": {"run": ["make test"], "paths": ["^src/"]}}` | The jobs of the local CI runner, for when GitHub Actions cannot run. Empty: one job that runs `checks`. |
| `token_prices`, `token_prices_date` | see `.claude/skills/qizzical/docs/tokens.md` | Dollars per million tokens for each model family. Set them when the built-in table is old. |
| `epic_protected` | `["^features/", "^tests/"]` | The paths that only a `test/*` branch may change on a PR into an `epic/*` branch. Empty: no epic rule. |
| `testgate_file`, `testgate_skip`, `testgate_env` | `"testgate.txt"`, `"testgate:"`, `"TESTGATE_STRICT"` | The test gate: its file, the start of its skip message, and the variable that opens every gate. See `.claude/skills/qizzical/docs/testgate.md`. Empty: no gate rule. |
| `code_index` | `"auto"` | `"auto"` uses Universal Ctags when it is on PATH; `"off"` turns the code index off. |

Start with `limit` at 2. Parallel agents on the same files mostly create
merge pain.

## Code index

`.claude/skills/qizzical/scripts/codeindex.py` answers "where is this name
defined?" and "what does this file hold?" without a whole-file read:

```
codeindex.py def NAME       one line per definition: kind, file:line, scope, signature
codeindex.py outline FILE   the symbols of FILE in line order
codeindex.py status         ctags found (with version), absent, or off
```

It uses Universal Ctags when `ctags --version` names it. The BSD ctags of
macOS and Exuberant Ctags count as absent. When ctags is absent or
`code_index` is `"off"`, each command prints one line that says so and exits
0: fall back to `rg`. The tags file lives under `git rev-parse --git-path
qizzical/tags` (never committed, one for each worktree) and rebuilds on its
own when a file changed. It gives no callers or usages: use `rg`.

## Use

1. Write or groom issues. Run `/qizzical scrum` to review the orchestrator's
   decisions, rank the issues, and turn the top ones into WPs.
2. Start a session on sonnet at effort low: `claude --model sonnet --effort low`.
3. Run `/qizzical`. Answer the escalations it sends.
4. Merge the corrections PR that it opens at the end of a run, if any.
5. Read the coach's issue. Turn the proposals you like into WPs.
6. Merge the rules PR that `/qizzical scrum` opens when you disagreed with a
   decision.
7. Between waves, edit `.qizzical/audit-lenses.md` to fit your code base,
   then run `/qizzical audit <name>` on opus.

## What is in the template

| Path | What |
| ---- | ---- |
| `.claude/skills/qizzical/docs/process.md` | The rules: roles, labels, lifecycle, gates, conflicts, the three loops |
| `.claude/skills/qizzical/docs/pull-requests.md` | The PR rules |
| `.qizzical/corrections.md` | The corrections ledger |
| `.claude/skills/qizzical/docs/tokens.md` | The token record of each WP: what it holds, how it is priced, its limits |
| `.claude/skills/qizzical/docs/review-eval.md` | The reviewer eval: how to run it, the cases file, how to collect cases |
| `.qizzical/review-eval-cases.json` | The eval cases of your project (ships empty) |
| `.claude/skills/qizzical/docs/adversarial-review.md` | The audit: principles, roles, finding format, workflow, exit gate |
| `.qizzical/audit-lenses.md` | The audit lenses of your project: a table and one brief for each lens. You edit it. |
| `.claude/skills/qizzical/docs/testgate.md` | The test gate of a story-first epic: file format, helper rules, a Python example, the CI switch |
| `.claude/skills/` | `/qizzical`, `/qizzical scrum`, `/qizzical coach`, `/qizzical decisions`, `/qizzical audit` |
| `.claude/agents/` | `implementer`, `test-author`, `pr-reviewer`, `coach`, `auditor`, `verifier` |
| `.qizzical/agentic.json` | The settings |
| `.claude/skills/qizzical/scripts/` | The scripts and their tests (no network in tests) |
| `.github/` | The PR template and the guard workflow |

## Licence

MIT. See [`LICENSE`](LICENSE).
