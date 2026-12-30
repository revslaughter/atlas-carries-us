# Pull Request Rules

These rules apply to every pull request (PR): from agents and from people.
Each review layer that runs checks these rules. A break of section 1 (closing
issues) is always a blocking finding.

---

## 1. Closing issues

1. **Lead with the closing lines.** If a PR closes an issue, the body starts
   with one line for each issue it closes:

   ```
   Closes #20
   Closes #21
   ```

2. **Use only `Closes`.** Do not use `Fixes`, `Resolves`, or other closing
   keywords. One keyword gives one pattern to read and to check.
3. **One issue on each line.** Write `Closes #20`. Do not write
   `Closes #20, #21` or `Closes #20 and #21`. GitHub closes only the first
   issue in those forms.
4. **No closing keywords after the leading lines.** A closing keyword
   anywhere else in the body is an error. This stops a PR from closing an
   issue by accident, for example with "this fixes #12" in a sentence.
5. **Refer without closing.** To mention an issue that the PR must not
   close, write `Refs #N`. You can write it anywhere.
6. **A work-package PR closes exactly its own issue.** Its first line is
   `Closes #<WP issue>`. It does not close a phase epic. The orchestrator
   closes an epic when its last work package merges.
7. **A PR that closes nothing** starts with its summary. It can use
   `Refs #N` lines.

### Examples

Correct:

```
Closes #20

## Summary
- Add the user repository
...
```

Wrong:

| Body | Why it is wrong |
| ---- | --------------- |
| `## Summary` … `Closes #20` at the end | The closing line is not at the top |
| `Fixes #20` | Use `Closes` |
| `Closes #20, #21` | One issue on each line |
| `This also fixes #12.` in the summary | Closing keyword outside the leading lines. Use `Refs #12` |

---

## 2. Titles

| PR kind | Title format | Example |
| ------- | ------------ | ------- |
| Work package | `[WP-NN] <issue title>` | `[WP-08] Memory UserRepository` |
| Contract change | `[WP-NNa] Contract change: <summary>` | `[WP-11a] Contract change: add ListRecent to ClusterRepository` |
| Fix | `[fix] <what is fixed>` | `[fix] CI caches the build` |
| Docs or process | `[docs] <summary>` | `[docs] Add a rule from a correction` |

Use the imperative mood after the prefix: "Add", "Fix", "Move". Do not use
"Added" or "Adds".

---

## 3. Templates

Use [`.github/pull_request_template.md`](../../.github/pull_request_template.md).
`.claude/skills/qizzical/scripts/pr-body.py --issue N` fills in its mechanical parts. Add
more templates under `.github/PULL_REQUEST_TEMPLATE/` when the project
needs them.

Fill in every section. If a section does not apply, write "None." Do not
delete it.

**Draft first.** An agent opens its PR as a draft. CI does not run on a draft.
An agent opens it with `gh api repos/{owner}/{repo}/pulls` (`-F draft=true`), never `gh pr create`, which fails in cloud sessions.
Each PR gets one reviewer: L1, or L2 in its place when the WP has `needs-L2`.
The orchestrator marks the PR ready after that reviewer approves
(`.claude/skills/qizzical/docs/process.md` sections 4.3 to 4.5, and 4.11). A person can open a PR as ready
when they want CI at once.

---

## 4. Body content

1. **Length:** at most 25 lines, not counting comments.
2. **Summary:** one bullet for each change. Say what changed. Do not say how
   you worked.
3. **Not met:** the acceptance criteria that this PR does not meet, each with
   a reason. Write "None." if all are met. Do not copy the criteria from the
   issue.
4. **Checks:** one line. Name the commands that you ran and that passed. Name
   each command that you did not run, and why. Do not list the files: the
   diff shows them.
5. **Language:** use plain words and short sentences. One idea in each
   sentence. Use no metaphors. Give a detail only when the reader needs it to
   act or to decide.
6. Do not paste secrets, tokens, or internal hostnames.

---

## 5. Scope

1. One work package per PR.
2. A file outside the owned files goes in a `## Extra files` section of the
   body, one line each: `` - `path`: why ``. The reviewer judges the reason.
   An existing test, a `protected`, `contract` or rules file still needs a
   scope request first (`.claude/agents/implementer.md`, rule 1).
3. No unrelated clean-ups. Open a new issue for them and write `Refs #N`.

---

## 6. After review

1. Push fix commits. Do not force-push a branch that has a PR.
2. Keep the leading `Closes` lines correct if the scope changes.
3. Reply to each finding: fixed in `<sha>`, or why not.
