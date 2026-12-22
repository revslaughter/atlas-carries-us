---
name: qizzical
description: "Use to run the agentic build loop on this repository: scrum and plan, apply the plan, implementers with one review per round, a delegate review on needs-human PRs, the developer for what it cannot decide, and the coach. Also: scrum, decisions, audit, coach, update."
version: "see VERSION: the release tag (vMAJOR.MINOR.PATCH) on the stable channel, the commit hash of main on edge"
user-invocable: true
argument-hint: "[scrum|noscrum] [cycle=N] [limit=N] [nocoach] · scrum · decisions · audit · coach · update · next · gate"
license: Apache 2.0
---

Qizzical runs a repository's build from its GitHub issues. This session keeps
agents running. Small agents do the work, each with a short prompt and the
scripts it needs. `qizzical next` prints each action; the developer takes each judgment.

## Setup

1. Run `.claude/skills/qizzical/scripts/qizzical context` once per session, with the project root as
   the working directory. Act on its lines as `reference/start.md` says.
2. Read nothing else yet. Each step below names the one file it needs.

## Commands

| Command | What it does | Reference |
| --- | --- | --- |
| (none), `run` | The full run: questions, scrum (unless skipped), plan, work, coach | [reference/start.md](reference/start.md) |
| `scrum` | Only the backlog meeting and its plan (a `scrum-master` agent drafts, you present) | [reference/start.md](reference/start.md) section 2 |
| `decisions` | The review of decisions made without the developer | [reference/decisions.md](reference/decisions.md) |
| `audit` | The adversarial audit between waves | [reference/audit.md](reference/audit.md) |
| `coach` | The repository coach on the last run | [reference/coach.md](reference/coach.md) |
| `update` | Pull qizzical and reinstall, after you ask the developer | [reference/start.md](reference/start.md) section 0 |
| `next`, `gate`, `guard`, `ci`, `tokens`, ... | A process script, through the launcher | `qizzical --help` |

Words in the command settle the questions of `reference/start.md`: `scrum`,
`noscrum`, `cycle=N` (WPs in this cycle), `limit=N` (implementers at once), `nocoach`.

## Rules for this session

1. You keep agents running. You decide nothing that a rule or the developer decides.
2. Start each agent with the exact prompt that a script printed. Add nothing.
3. The rules are in `.claude/skills/qizzical/docs/process.md`. Agents read it. You read it only when
   a step of a reference file sends you there.
4. The settings are in `.qizzical/agentic.json`. The records of this project
   (corrections, lessons, lenses) are in `.qizzical/`.
5. Write to the developer only when a reference file says to.
