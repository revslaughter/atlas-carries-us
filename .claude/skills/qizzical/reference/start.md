# Start of a run: the questions

Ask these in order with the question tool, unless the developer already answered
in the command (for example `/qizzical noscrum cycle=2`). Never ask what the
command settles. Keep each question short.

## 0. Before the questions

1. Run `.claude/skills/qizzical/scripts/qizzical context`. Note its `CYCLE_START`: the
   cycle keeps this one, also when you run `context` again.
2. `UPDATE_AVAILABLE`: ask once: update now, update later, or skip this version.
   On "update now" run `.claude/skills/qizzical/scripts/qizzical update`, then tell the developer
   to start `/qizzical` again, because the skill files changed.
3. `SETTINGS MISSING`, or `GH NOT LOGGED IN`: tell the developer what to run. Stop.
4. `INSTALL_MISSING`: tell the developer the text of the line. Stop: the agents
   would work without the skill. `INSTALL_CHANGED`: tell them once, and go on.
5. This session should run on a low-cost model at low effort. If the developer
   does not know it does, say so once, and go on.

## 1. Scrum first?

Question: "Run a scrum first?" Options:
1. **Yes, scrum first (Recommended).** The backlog gets a plan, you review it, then work starts.
2. **Skip the scrum.** Work on the ready WPs as they stand.

The command words `scrum` and `noscrum` answer this.

## 2. The scrum (only when it ran)

The work splits in two. A `scrum-master` agent reasons. You stay mechanical.

1. Start the `scrum-master` agent with the prompt `Draft the scrum plan.` (add
   the focus when the developer gave one). It writes `.qizzical/plan.json` and
   `.qizzical/plan.md`, and returns one `PLAN` line.
2. Show the developer the plan. When a tool that publishes an artifact is
   available, publish the content of `.qizzical/plan.md` as an artifact page and
   give the link. Otherwise show the file. Put its questions to the developer,
   one at a time, recommendation first.
3. The developer accepts the plan, or changes it. For changes, start the
   `scrum-master` again with `Revise the scrum plan: <their changes, word for
   word>.` Show only what changed.
4. Nothing goes to GitHub before the developer accepts. On acceptance run
   `.claude/skills/qizzical/scripts/qizzical scrum apply .qizzical/plan.json --dry-run`, then without
   `--dry-run`, then `.claude/skills/qizzical/scripts/qizzical snapshot` once. `apply` sets the
   `status:*` labels of the WPs that the plan touched, so the snapshot shows
   `status labels to fix: none`. Report in one line:
   `Plan applied. Queue: #A, #B, #C.`
5. Rules of the scrum file (`reference/scrum.md`, steps 8 and 9) apply to this
   step. Do not change a label, comment, or issue by hand.

## 3. The run

Ask in one call, skipping what the command settled:

1. **How many WPs this cycle?** `cycle_limit` of the settings is the default. Offer 1, 2 or 4.
   The answer is `--cycle-limit` of `next`. It is not `limit`, the most implementers at once.
2. **Coach at the end?** Yes (default) or no.

Then follow reference/run.md.
