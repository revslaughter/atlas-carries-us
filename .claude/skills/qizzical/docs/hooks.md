# Repo hooks

A repo adds its own rules to the qizzical workflow with hooks. The skill runs them next to its own checks. A hook can add a finding. A hook cannot remove or waive a finding of the skill.

Settings (`.qizzical/agentic.json`) cover patterns. Use a hook when a rule needs logic: parsing code, reading other PRs, running the repo's own tools.

## 1. Layout

1. A hook is an executable file in `.qizzical/hooks/<point>/`.
2. The skill runs the files of a point in name order: `10-layers`, `20-names`.
3. A file without the executable bit does not run. `hooks.py list` and `qizzical doctor` warn about it.
4. The skill ignores folders, names that start with `.`, `_` or `test_`, and `README.md`. Keep a hook's tests beside it with a `test_` name.
5. `.qizzical/` is in the default `protected` list. A WP PR changes a hook only when its issue names the file.
6. The setting `hook_timeout` (seconds, default 60) limits each run.

## 2. The protocol

1. The hook reads one JSON object on standard input and prints one JSON object on standard output. It exits 0.
2. Every input holds `version` (1), `point`, and `root` (the checkout that holds the code to read). The hook runs in `root`.
3. The hook gets only these environment variables: `PATH`, `HOME`, `LANG`, `LC_ALL`, `TMPDIR`, `CI`, `GH_TOKEN`, `GITHUB_TOKEN`, `GH_REPO`, `SCRUM_REPO`, `GITHUB_REPOSITORY`, and any `QIZZICAL_*`.
4. A hook that exits non-zero, runs too long, or prints no JSON object has failed.

## 3. Trust

1. A hook is repo code that runs with the developer's `gh` login. Treat it like a CI step.
2. CI runs the guard from the base commit, and the hooks come from that commit too. A PR cannot change the hook that checks it. The first PR that adds a hook runs its own copy.
3. A failed `check-diff` hook adds one blocking finding that names the hook. A failed `pre-start` or `audit-lenses` hook adds a warning.

## 4. The points

### `check-diff`

Runs in `pr-guard.py` (every PR except an `epic/*` branch into `main`), in `l2-precheck.py`, and in its pre-push form with `--issue`.

Input:

```json
{"base": "<sha>", "head": "<sha>", "base_ref": "main", "head_ref": "wp-12",
 "files": [{"path": "internal/a.go", "status": "added|modified|deleted"}],
 "pr": 123, "issue": 45, "issue_body": "...", "labels": ["wp"]}
```

`pr` is null in the pre-push form. `issue` and `issue_body` are null when the PR closes no issue.

Output:

```json
{"findings": [{"severity": "block", "rule": "layers", "file": "internal/a.go",
               "line": 12, "message": "imports internal/repository"}]}
```

1. `severity` `note` prints and does not fail. Any other value blocks.
2. The skill prints `<rule>: <file>:<line> <message>`.
3. In the guard, a blocking finding fails the PR. In `l2-precheck.py`, it joins the findings as evidence.

### `pre-start`

Runs from `hooks.py pre-start N ... [--post]`, when WPs start.

Input: `{"issues": [{"number": 45, "title": "...", "body": "...", "owned": ["internal/a/"], "owned_prose": ["..."]}]}`.

Output: `{"comments": [{"issue": 45, "marker": "prefix-notice", "body": "..."}]}`.

The skill adds the heading `**Orchestrator note.**` and the line `<!-- marker -->`. It skips an issue that already holds the marker.

### `resolve-conflict`

Runs from `resolve-deps.py PR`, in the worktree, after the skill takes our side of each conflicted `deps_files` file.

Input: `{"conflicted": ["go.mod", "go.sum"], "base_ref": "main", "head_ref": "wp-12"}`. The hook runs in the worktree.

Output: `{}` and exit code 0 when the tree is repaired and verified. Any other result stops the merge; nothing is pushed.

The hook may change only `deps_files`. `resolve-deps.py` checks that, and stops when the hook changes another file.

### `audit-lenses`

Runs from `audit.py lenses [--tag TAG]`. It adds lenses that a static lens file cannot hold, for example one lens for each service folder at the audit tag.

Input: `{"tag": "audit/x", "commit": "<sha>"}`. The hook reads the frozen tree in `root`.

Output: `{"lenses": [{"name": "...", "goal": "...", "files": ["svc/billing/"], "model": "opus", "questions": ["..."]}]}`.

1. The skill numbers the lenses after those of the lens file.
2. A lens needs a name, a goal, a model (`sonnet` or `opus`), and one question. Else the skill drops it with a warning.
3. An auditor gets its lens and the audit tag. It gets no other hook data: no finding, no rule, no output of another point.
