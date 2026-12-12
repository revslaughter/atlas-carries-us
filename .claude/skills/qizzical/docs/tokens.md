# Token record

How to count the tokens of each merged work package (WP), and its fix
rounds. The goal is a before and after figure for each change to the
process: a reviewer prompt, a model label, a rule.

`.claude/skills/qizzical/scripts/token-report.py` does the counting. `after-merge.py` runs
it after each merge. It needs the transcripts, so it works only on the
machine that ran the session.

---

## 1. What Claude Code records

1. `/usage` shows the tokens of the current session by model. It does not
   split them by subagent or by WP
   ([costs](https://code.claude.com/docs/en/costs)).
2. Every session writes a transcript:
   `~/.claude/projects/<project>/<session>.jsonl`. Each subagent writes its
   own: `<session>/subagents/agent-<id>.jsonl`
   ([subagents](https://code.claude.com/docs/en/sub-agents)). Claude Code
   deletes them after `cleanupPeriodDays` (30 by default).
3. Each API response in a transcript carries `usage`: `input_tokens`,
   `cache_creation_input_tokens`, `cache_read_input_tokens`, and
   `output_tokens`. Each line also carries the model and the `effort`. One
   response can span several lines with the same message ID.
4. A cloud container is deleted after the session. Its transcripts go with
   it.

## 2. Record

`.claude/skills/qizzical/scripts/token-report.py wp --issue N --pr M --post` writes one record for
one WP, right after the merge, as a comment on the WP issue. A comment
outlives the container and needs no PR.

````
<!-- tokens -->
```json
{"wp": "WP-12", "issue": 629, "prs": [710], "rounds": 1,
 "labels": ["effort:medium", "model:sonnet"],
 "session_ids": ["3f2c..."], "orchestrator_model": "claude-opus-4-7",
 "agents": [{"role": "implementer", "model": "claude-sonnet-5-5", "effort": "medium", "n": 80,
             "in": 52, "cache_write": 90000, "cache_write_1h": 0,
             "cache_read": 2100000, "out": 41000}],
 "orchestrator": {"n": 12, "in": 14, "cache_write": 22654, "cache_write_1h": 22654,
                  "cache_read": 1482490, "out": 4927},
 "session_total": {"3f2c...": {"n": 300, "in": 0, "cache_write": 0,
                               "cache_write_1h": 0, "cache_read": 0, "out": 0}}}
```
````

| Field | Source |
| ----- | ------ |
| `agents` | Each subagent transcript whose first prompt names the issue or a PR (`WP-NN, issue #N.`, `Review PR #M.`, `L2 review PR #M.`). The role comes from the prompt: `implementer`, `reviewer` (L1), `reviewer-l2`, `test-author`, or `other`. A subagent counts one time, also when the WP spans several sessions (the file name `agent-<id>.jsonl` is the key). |
| `orchestrator` | Each response of a main session whose tool calls name the issue or a PR. |
| `orchestrator_model` | The models of those responses, sorted, joined with a comma. |
| `session_ids` | The ID of each main session transcript that names the WP. Empty when only a subagent transcript names it (then `session_total` is `{}` too). |
| `session_total` | A map from each session ID to the totals of all responses of that session, at the time of the record: the four token kinds, `cache_write_1h`, and `n`. Shared work is in it. |
| `n` | The count of responses. Cost is about the count times the context size, so a reader needs both. |
| `cache_write_1h` | The part of `cache_write` with the 1-hour lifetime (`usage.cache_creation.ephemeral_1h_input_tokens`); 0 when a response has no such field. |
| `labels` | The `model:*`, `effort:*`, and `needs-L2` labels of the issue at the time of the record. |
| `rounds` | The `review:L1` comments on the PRs, minus one. GitHub holds them, so nobody counts by hand. |

An old record holds `orchestrator_unattributed` (the rest of the session)
and no `session_ids`, `session_total`, `n`, or `cache_write_1h`.
`summary` takes `orchestrator` plus `orchestrator_unattributed` as its
session total. When no transcript names the WP, `wp --post` posts nothing
and prints `token-report: no transcript names #N`.

The four token kinds stay apart. Their prices differ: a cache read costs
about a tenth of an input token. One sum would hide where the cost is.

## 3. Report

`.claude/skills/qizzical/scripts/token-report.py summary [--since <date>]` reads the records back
from the closed WP issues (default: closed in the last 30 days). It groups them by session (the first of the
`session_ids`; an old record is its own group). For each group it prints
the session line (its entry in `session_total`, taken from the record where
the `n` of that session is largest), then one row for each WP with its
dollars. Sessions that head no group (the second session of a WP that spans
two) print last, under "other sessions". It never adds the `orchestrator` fields of several
WPs into a session total.

Dollars come from a price table: input, output, and cache read, in dollars
per million tokens, for each model family. A 5-minute cache write costs 1.25
times the input price and a 1-hour write 2 times. Agents are priced by their
model, the orchestrator by `orchestrator_model`. A model name that holds the
family name (`sonnet`, in `claude-sonnet-5-5`) uses that row.

The table is the `token_prices` setting of `.qizzical/agentic.json`, with its
date in `token_prices_date`. The setting replaces the whole table. When it is
empty, the script uses `DEFAULT_PRICES`, a table of one date (the line
`Prices of <date>` of each report shows it). Prices change, so set the
setting from the vendor's price page when that date is old, and for any model
that the table lacks:

```json
{"token_prices": {"opus": {"in": 5.0, "out": 25.0, "cache_read": 0.5},
                  "sonnet": {"in": 3.0, "out": 15.0, "cache_read": 0.3}},
 "token_prices_date": "2026-11-16"}
```

Marks on a row:

| Mark | Meaning |
| ---- | ------- |
| `old` | No `cache_write_1h` in the record: every write is priced at 1.25 times, so the row can understate the cost. |
| `?` | The model matches no family (an old record has no `orchestrator_model`): the dearest row of the table, an upper bound. |

## 4. Use

1. Before a change: post records for the merged WPs of one orchestrate run.
2. After the change lands: do the same for the next run of similar WPs.
3. Compare the means of `out`, `cache_write`, and `rounds`.

## 5. Limits

1. The orchestrator share is a lower bound. A response that names no PR or
   issue (thinking about the plan, reading the rules files) is only in
   `session_total`.
2. Transcripts exist only on the machine that ran the session. Post the
   record before the cloud session ends.
3. Fix rounds count L1 comments. A round that ends in a contract change
   request leaves no L1 comment.
4. Responses that name two WPs count in full for both. The session total
   makes that harmless for a session cost, but the WP shares of one session
   can add to more than the session.
5. A WP that spans several sessions sits under its first session in
   `summary`.
6. Old records on closed issues stay as they are. A record with no agent
   data stays empty.
7. The prices are a hand-kept table. Update the `token_prices` setting and
   its date when they change.
8. The split of the cache writes (section 6) is an estimate, not a count
   of tokens. See there.

## 6. Cache writes

`.claude/skills/qizzical/scripts/token-report.py writes PATH [PATH ...] [--json]` reads main and
subagent transcripts and says where their cache-write tokens came from. It
needs no network and no `gh`. Each response counts one time (by message
ID). For each transcript it prints one row for each source: the tokens, the
share, and the dollars (each write priced by its lifetime, 1.25 or 2 times
the input price). With several paths it adds a table of totals. It also
prints the 5 largest single writes: the tokens, the source, and the first
80 characters of the tool input.

A response whose model is `<synthetic>`, or whose usage is all zero (an
error, with no API call behind it), does not count. The content that entered
before it, and a `compact_boundary` before it, pass to the next real
response, and the wait of that response counts from the real one before.

The `cache_creation_input_tokens` of a response go to one source, the first
rule that fits:

| Source | Rule |
| ------ | ---- |
| `start` | The first response of the transcript: system prompt, tools, project instructions, first prompt. |
| `compaction` | The first response after a `compact_boundary` entry. |
| `cache-miss` | The `cache_read_input_tokens` fall more than 2,048 tokens below the context of the response before (its read plus its write), and that context held more than 20,000 tokens. A shared prefix of 55,000 to 60,000 tokens stays cached after a miss, so the rule compares with the whole context, not with a share of it. The table also gives the count, the median wait before them (from the `timestamp` fields), and how many followed a change of model. |
| `other` | Nothing entered since the response before (no output, no tool result, no user text), so there is nothing to split. |
| a tool name | Otherwise the content that entered since the response before. Each tool result counts under the name of its tool (found by `tool_use_id`; tools of one MCP server count together, `mcp__github__*`). The text of the user, and a `queued_command` attachment (a task notification, for example the result of a background agent), count under `user`, and the output of the response before (text, thinking, tool inputs) under `assistant output`. |

Limit: a response that fits the last rule is split among its parts by their
size in characters. Characters are not tokens (code, JSON, and prose differ),
so the split is an estimate, not a count of tokens. A tool result whose tool
call is not in the file counts under `unknown-tool`.
