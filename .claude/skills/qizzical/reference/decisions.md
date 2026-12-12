# Decisions review runbook

The rules are in `.claude/skills/qizzical/docs/process.md`, sections 9.1 and 9.2.

`/qizzical scrum` runs steps 2 and 3 in its standup and steps 4 and 5 at its end.
Run this skill alone only between meetings.

**Argument:** optional start date `YYYY-MM-DD`. The default is seven days
ago.

The developer has decision fatigue. Ask one question. Bring a proposal.

1. Run `.claude/skills/qizzical/scripts/decisions.py --since <date>`. If it prints
   `no decisions`, tell the developer in one line and stop.
2. Show the list to the developer, grouped by kind as the script prints
   it, with a number for each decision. Mark at most three decisions that
   you would question, each with one sentence of reason. Then ask one
   question: "Which numbers do you disagree with?" "None" is a full answer.
3. For each decision that the developer disagrees with, agree the rule in
   one sentence. Propose the rule text and the file that it belongs in
   (section 9.1, rule 2.1). One answer from the developer covers all the
   rules.
4. Write the rules and the rows of `.qizzical/corrections.md` (source:
   `decisions review`) in one docs PR on the branch
   `docs/decisions-<YYYY-MM-DD>`. Search `.qizzical/corrections.md` first: a
   repeat names the first row and proposes a script or a gate
   (section 9.1, rule 3).
5. Start one fresh reviewer on the PR, as for any PR of the orchestrator
   (process section 2: the developer merges the orchestrator's own PRs). Give the developer the link. Do not merge it.
