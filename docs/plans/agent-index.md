# Plan: a fast code index for agents

This plan proposes how `acu` can give a coding agent fast, exact answers
about a repository: where a name lives, what uses it, and where a piece of
text sits in the code. It builds on the map and the MCP server that exist
today ([`mcp.md`](../mcp.md)).

Status: draft 1.

## Problem

An agent that starts work in a repository spends its first many turns on
orientation. It runs `ls`, `grep` and `cat`, and reads whole files to find
one function. Each turn costs time and tokens.

`acu mcp` already answers structural questions (`search`, `symbol`,
`neighbours`, `path`, `trace`). Two gaps stop it from serving as the
agent's first tool:

1. **Start-up.** `acu mcp -c atlas.yaml` runs every adapter at each start.
2. **Text.** `search` reads names, IDs and first doc sentences only. It
   cannot find an error message, a string literal, or a comment inside a
   function body. The agent falls back to `grep`, and `grep` returns lines
   without saying which function holds them.

## Measurements

Measured on this container with a release build, warm file cache unless
noted. The prototype for text search sits outside the repository; its
method appears below each table.

### Where the time goes now

| Step | chi (Go) | Cobra (Go) | Flask (Python) | Hono (TypeScript) |
| --- | --- | --- | --- | --- |
| `acu extract`, first run | 21.2 s | 1.9 s | 1.3 s | 7.4 s |
| `acu extract`, second run | 0.27 s | 0.29 s | 1.2 s | 7.8 s |
| `atlas.json` size | 0.4 MB | 0.5 MB | 0.7 MB | 3.0 MB |
| `acu mcp -d atlas.json`, ready | 19 ms | — | — | 87 ms |
| `acu mcp -c atlas.yaml`, ready | — | — | — | 6.9 s |
| `search` call | 0.7–1.1 ms | — | — | 1.6–2.7 ms |

The first chi run includes Go's module download and build cache. The
adapters set the cost. Loading a finished map and answering a query take
milliseconds.

### Text search

The prototype reads every text file under a folder into memory, then runs a
case-insensitive literal search with the `regex` crate. It compares a plain
scan with a trigram index (each 3-byte sequence maps to the files that hold
it; a query scans only the files that hold all its trigrams).

| Code base | Text | Read (warm) | Trigram build | Trigram size | Scan, rare word | Trigram, rare word | Scan, common word |
| --- | --- | --- | --- | --- | --- | --- | --- |
| chi | 0.4 MB | 1 ms | 20 ms | 0.4 MB | 0.07 ms | 0.006 ms | 0.13 ms |
| Hono | 3.5 MB | 6 ms | 71 ms | 2.0 MB | 0.6 ms | 0.05 ms | 1.0 ms |
| this repository | 9.3 MB | 14 ms | 206 ms | 5.4 MB | 1.8 ms | 0.06 ms | 2.0 ms |
| Go standard library | 94 MB | 173 ms (1.1 s cold) | 1.85 s | 46 MB | 20 ms | 1.6 ms | 23 ms |

ripgrep takes about 80 ms for one search over the Go standard library,
because it reads the files again each time.

**Result:** a plain scan over text held in memory answers in under 25 ms up
to about 100 MB of source. A trigram index saves at most about 20 ms per
query at that size, and costs seconds to build and memory to hold. This plan
therefore holds text in memory and scans it. It adds no trigram index and no
database.

## Design

### 1. Cache the adapters' output

1. After each adapter run, `acu` writes the adapter's document to a cache
   folder, `.atlas-cache/` beside `atlas.yaml` (git ignores it; `acu`
   writes a `.gitignore` inside it).
2. The cache key for one language entry holds:
   - `acu`'s version and the adapter's version;
   - the language entry and its entry-point plugins from `atlas.yaml`;
   - the commit (`git rev-parse HEAD`) of the repository root;
   - a hash of `git status --porcelain=v2 -z` output and of the content of
     each file it names as changed or untracked.
3. On start, `acu mcp -c`, `acu serve -c` and `acu extract` look up each
   key. A hit loads the document and skips the adapter. A miss runs the
   adapter and stores the result.
4. `acu` keeps the newest three entries per language and deletes older ones.
5. `--no-cache` skips the lookup.

This item also serves the hosted service ([`live-service.md`](live-service.md),
"Prepare in the code now", item 1).

### 2. Hold the project's text in memory

1. When a snapshot loads, `acu` reads every file that git tracks under each
   root, as `read_source` already permits: no hidden files, no file over
   2 MB, no file with a NUL byte in its first 8 KB.
2. For each file, `acu` builds an interval table from the symbols' and
   members' `location` (`path`, `line`, `endLine`). A line number then maps
   to the innermost symbol that spans it.
3. The text lives beside the snapshot. A new snapshot reads it again.

### 3. A `grep` tool

| Parameter | Meaning |
| --- | --- |
| `query` | The text to find. Literal unless `regex` holds true. |
| `regex` | Read `query` as a regular expression (Rust `regex` syntax). |
| `case` | `true` for a case-sensitive search. Default `false`. |
| `paths` | Glob patterns that limit the files, such as `src/**/*.rs`. |
| `page` | The page, as in the other tools. |

The answer groups hits by symbol:

```text
Matches for "session token" (14 files, 40 lines), page 1 of 2

function cli/src/mcp/mod.rs#http_service — cli/src/mcp/mod.rs:433-517
  451: // Every call needs the session token.
  470: return unauthorized("acu: the MCP request lacks the session token; …")
file docs/mcp.md (no symbol)
  48: 4. Over HTTP, every call to `/mcp` needs the session token. `acu serve` and
…
Next: call symbol or read_source with an ID from the list.
```

1. Hits in the same symbol share one heading. The heading names the
   symbol's kind, ID and lines.
2. A hit outside every symbol, or in a file the map does not cover, gets
   the heading `file <path> (no symbol)`.
3. Each line shows at most 160 characters.
4. A page holds at most 30 lines of hits.
5. A regular expression that fails to compile returns an `acu:` error with
   the parser's message.
6. The scan stops after 2,000 hits and says so.

### 4. A command-line form

`acu query <tool> [args]` runs one read tool against the cached map and
prints its text to standard output. An agent without MCP support can then
call it through its shell, for example
`acu query grep -c atlas.yaml "session token"`. It loads the map from the
cache and fails with an `acu:` message on a cache miss rather than running
the adapters, unless `--extract` asks for a run.

### 5. Staleness

The map describes the code at extraction time. An agent edits the code.

1. Before each read tool call, `acu` checks the size and modification time
   of each tracked file against the values at load.
2. A changed file's text gets read again, so `grep` always sees the current
   text.
3. The symbols of a changed file keep their old lines. `grep` marks their
   headings `(stale: file changed since extraction)`.
4. A new tool, `refresh`, runs the adapters again and loads the new map.

## What this plan leaves out

1. **Embeddings and semantic search.** They need a model at run time. That
   adds a large dependency or a network call; `AGENTS.md` asks first for
   both. The exact tools may suffice; measure first (see "Evaluation").
2. **A database file.** SQLite with a trigram tokenizer would add a native
   dependency. The measurements show no need for it up to 100 MB.
3. **A change to the data format.** The cache stores adapter output as it
   stands. `grep` reads the source files, not new fields.

## Evaluation

1. Pick ten questions per corpus project (chi, Cobra, Flask, Hono), such as
   "Which function returns the 405 response?" Check each answer against the
   code.
2. Run an agent on each question three ways: shell tools only; `acu mcp`
   today; `acu mcp` with `grep` and the cache.
3. Count turns, tokens and wall time to a correct answer.
4. Keep `grep` only if it cuts turns or tokens.

## Work items

1. The cache (design item 1), with tests for hit, miss and a dirty tree.
2. The text store and interval table (item 2).
3. The `grep` tool, its schema in `src/mcp/mod.rs`, a row in `mcp.md`, and
   checks in `tests/e2e/mcp.mjs`.
4. `acu query` (item 4).
5. Staleness and `refresh` (item 5).
6. The evaluation.

## Open questions

1. Should the cache live beside `atlas.yaml` or under the user's cache
   folder (`$XDG_CACHE_HOME/acu`)?
2. Should `grep` also search `atlas.yaml` text (regions, tour)?
