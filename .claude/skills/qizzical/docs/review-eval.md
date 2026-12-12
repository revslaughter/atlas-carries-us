# Reviewer evaluation

`.claude/skills/qizzical/scripts/review-eval.py` scores a reviewer agent on past PR heads
whose defects you already know. Run it before you merge a change to
`.claude/agents/pr-reviewer.md`. The score shows
whether the change helps, hurts, or does nothing. Without it, a reviewer
change rests on a guess.

The tool matches text and judges nothing more. A person reads each miss.

---

## 1. What it scores

1. A **case** holds one PR head that a review saw.
2. A **defect** case holds a head with a real defect that a blocking review
   found. A new review **hits** the case when one blocking finding names the
   case's file (the full path from the repository root, with or without
   `:line`) and one of its key words. Case does not matter. A key word
   matches whole words only.
3. A **clean** case holds a head that merged with no known later defect.
   Each blocking finding in its review counts as a **false block**.
4. A defect case with no comment file reads `miss`, marked `no comment`. A
   clean case with no comment file, or a comment without the
   `<!-- review:` marker, reads `no review` and stays out of the totals.
5. The totals are the defect cases hit, the clean cases with a false block,
   and the count of false blocking findings.

Compare the totals of the same reviewer file before and after a change.
Never compare two reviewers: a case that only L2 can find reads `miss` for
L1 by design.

## 2. Run an eval

A session that can start agents runs it. Your own Claude Code session works.

1. Print the prompts. `<agent>` is `pr-reviewer` (run it on opus for layer 2):

   ```
   .claude/skills/qizzical/scripts/review-eval.py prompts --reviewer <agent>
   ```

   Each prompt follows a header line `=== <case id> (<agent>) ===`. The
   prompt reads `Eval: review <sha> against issue #<n>.`
2. For each case, start one fresh agent of that type with the Agent tool and
   `isolation: "worktree"`. The prompt of the case is its whole prompt.
   Never reuse an agent for a second case: it would carry the first review
   in its context. Run at most six at once.
3. The agent posts nothing and returns the comment text (the "Eval mode"
   section of each reviewer file says how). Save each text as
   `DIR/<case id>.md`.
4. Score the folder:

   ```
   .claude/skills/qizzical/scripts/review-eval.py score DIR
   ```

   It prints `hit` or `miss` for each defect case, `ok` or `false block` for
   each clean case, and the totals. `--json` prints the same as JSON.

To score a change, run steps 1 to 4 twice: once for the reviewer file on
`main`, once for the file in the PR. The agent definition comes from the
checkout that your session works in, so start each pass in a session on the
version under test.

## 3. The cases file

The cases are in `.qizzical/review-eval-cases.json`. The file ships with
no cases and one example under `example`, which the loader ignores. With no
cases, `prompts` and `score` stop with a message and print no score: a
score of 0 out of 0 would look like a pass.

| Key | Use |
| --- | --- |
| `id` | A unique name of letters, digits, `.`, `_`, and `-`. It names the comment file. |
| `kind` | `defect` or `clean` |
| `pr`, `issue` | The PR number, and the WP issue that it closes |
| `sha` | The full 40-character ID of the head that the review saw. For a clean case, the head that merged. |
| `file` | A defect case: the path that the finding names, from the repository root. A clean case: `null`. |
| `defect` | One line for people: what was wrong. A clean case: `none known`. |
| `keywords` | A defect case: one to three words that another review of this defect would likely use. A clean case: `[]`. |

```json
{"id": "pr12-a", "kind": "defect", "pr": 12, "sha": "<40 hex characters>",
 "issue": 9, "file": "src/orders/total.py",
 "defect": "the total adds the discount to the price instead of subtracting it",
 "keywords": ["discount", "subtract"]}
```

Add cases in a docs PR. The file lives in `docs/agentic/`, so the default
`protected` setting does not guard it.

## 4. Collect cases from your own blocked reviews

Your reviews hold the best cases: real defects in your own code, in your own
words. Collect them as the project runs.

**Defect cases**

1. Find the PRs that a review blocked.
   `.claude/skills/qizzical/scripts/review-layers.py --since <date> --by-layer` prints each
   PR with its review rounds. A round with `b=` above 0 blocked.
2. Read the blocking finding in the PR comment. Keep it only when the
   defect was real: the next push fixed it, and the fix agrees with the
   finding. A finding that a reviewer got wrong is no defect case.
3. Find the head that the reviewer saw: the last commit pushed before that
   comment. List the commits with their dates, and compare them with the
   time of the comment:

   ```
   gh api repos/OWNER/REPO/pulls/<PR>/commits --jq '.[] | [.sha, .commit.committer.date] | @tsv'
   gh api repos/OWNER/REPO/issues/<PR>/comments --jq '.[] | [.created_at, .html_url] | @tsv'
   ```

   A committer date can differ from the push time. If a commit sits near the
   comment, check that the finding applies to it.
4. Check that the head is fetchable: `git fetch origin <sha>`. A head that
   the remote no longer serves cannot be a case.
5. Copy the file path from the finding. Choose one to three key words. Prefer
   a name from the code (a function, a field, an error) to a common word, so
   that a review of the same defect uses it too.
6. Add the case. Run `prompts` for it, and run the current reviewer on it
   once. A defect that the current reviewer misses is a **useful** case. It
   shows what to fix.

**Escapes.** A defect that merged past a review is the best case of all.
Issues that start with `Regression of #N` name the PR that caused them
(`.claude/skills/qizzical/scripts/regressions.py --since <date>`). Take the head that merged:
`gh api repos/OWNER/REPO/pulls/<PR> --jq .head.sha`. The `file` is where the
fix changed the code.

**Clean cases.** Take merged WP PRs whose review approved and that no
`Regression of #N` line names. Use the head that merged. Add a few: with
none, a reviewer that blocks every PR would score perfectly.

## 5. Limits

1. A few cases give a noisy score. A change that moves one case may be luck.
   Read the misses before you decide.
2. The match is mechanical. A finding that names the file and a key word
   but misreads the defect counts as a hit. A finding in other words counts
   as a miss.
3. "Eval mode" tells the agent to read no later commit and no PR comment.
   Nothing enforces it.
4. Each run starts one agent for each case, so it costs real tokens.
5. A head that the remote stops serving ends its case. Check the cases now
   and then with `git fetch origin <sha>`.
