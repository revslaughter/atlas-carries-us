# Plan: a fast code index for agents

This plan proposes how `acu` can give a coding agent fast, exact answers
about a repository: where a name lives, what uses it, and which function,
test or doc section holds a piece of text. It builds on the map and the MCP
server that exist today ([`mcp.md`](../mcp.md)).

Status: draft 3, after two reviews.

## Problem

An agent that starts work in a repository spends its first turns on
orientation. It runs `ls`, `grep` and `cat`, and reads whole files to find
one function. Each turn costs seconds and tokens. The turn count matters far
more than the milliseconds inside one tool call.

`acu mcp` already answers structural questions (`search`, `symbol`,
`neighbours`, `path`, `trace`) in 1 to 3 ms. Two gaps stop it from serving
as the agent's first tool:

1. **Start-up.** `acu mcp -c atlas.yaml` runs every adapter at each start:
   up to 8 s for Hono, 21 s for chi on a first run.
2. **Text.** `search` reads names, IDs and first doc sentences only. For an
   error message, a string literal or a route, the agent falls back to
   `grep`. `grep` returns bare lines, so the agent then opens files to learn
   which function or test holds each line.

## Goals

1. An agent gets a useful map within 0.2 s of start when the code has not
   changed since the last extraction.
2. One `grep` call answers "where does this text occur, and inside what".
   Each hit names the symbol, test or doc section that holds it. The answer
   costs no more tokens than plain `grep -n` output, within 50 %.
3. After the agent edits code, every answer that rests on a changed file
   carries a mark. No answer drops a mark to look cleaner.
4. No change to the data format, no database, no trigram index.

## Measurements

Release build, this container, warm file cache unless noted. The scripts
live outside the repository; the evaluation (below) will publish them.

### Where the time goes now

| Step | chi (Go) | Cobra (Go) | Flask (Python) | Hono (TypeScript) |
| --- | --- | --- | --- | --- |
| `acu extract`, first run | 21.2 s | 1.9 s | 1.3 s | 7.4 s |
| `acu extract`, second run | 0.27 s | 0.29 s | 1.2 s | 7.8 s |
| `acu mcp -d atlas.json`, ready | 19 ms | — | — | 87–96 ms |
| `search` call | 0.7–1.1 ms | — | — | 1.6–2.7 ms |

The adapters set the cost. Loading a finished map takes milliseconds.

### Text search needs no index

1. ripgrep over the files git tracks takes 7 to 13 ms on chi, Flask and
   Hono.
2. `git ls-files --cached --others --exclude-standard` takes 3 to 4 ms on
   this repository.
3. A scan with the `regex` crate over the Go standard library (94 MB,
   9,956 files, read by a folder walk, since that tree has no git) took
   20 ms with the text in memory. A trigram index cut that to 1.6 ms, but
   took 1.85 s and 46 MB to build.

At these sizes a scan per call costs nothing next to an agent's turn. The
plan reads files at each call and keeps no text store.

### Labels: what holds each hit

Two prototypes ran ripgrep over the tracked files and labelled each hit
from the map. Prototype 2 holds the rules that design item 2 adopts.

| Query | Hits | In mapped files | Symbol | Doc | Section | Heading | File only | Groups | Output vs `rg -n` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| chi `405` | 22 | 5 | 2 | 3 | 0 | 16 | 1 | 11 | 2.2 KB vs 1.6 KB |
| Flask `/create` | 18 | 2 | 1 | 1 | 10 | 4 | 2 | 10 | 1.7 KB vs 1.6 KB |
| Flask `application factory` | 12 | 1 | 1 | 0 | 11 | 0 | 0 | 9 | 1.3 KB vs 1.0 KB |
| Hono `Content-Type` | 458 | 54 | 47 | 3 | 0 | 404 | 4 | 125 | 42.9 KB vs 45.4 KB |
| Cobra `unknown flag` | 17 | 0 | 0 | 0 | 1 | 16 | 0 | 11 | 2.2 KB vs 1.4 KB |

Labelling took 7 to 80 ms in Python on top of ripgrep. Both sizes cut each
line at 140 characters.

Findings:

1. Only 18 to 28 % of tracked lines lie inside a mapped symbol. The maps
   leave out tests, examples and docs, so a label from the map alone fails
   for most hits.
2. A review checked the heading rule against the Go and Python parsers on
   every line outside the map: chi 6,432 right, 0 wrong; Cobra 7,275 right,
   92 wrong; Flask 5,329 right, 22 wrong. The wrong ones sit in raw strings
   that hold code, and in multi-line decorator arguments. Prototype 1 had no
   closing rule; prototype 2 adds one (item 2) to cut these further.
3. Prototype 1 grouped hits by the full heading chain: 400 groups for 458
   Hono hits, and 2.3 times the size of `rg -n`. Grouping by the outermost
   heading brings the size down to that of `rg -n`.
4. All 4,181 symbol spans in the four maps nest; none cross. Some symbols
   share one span (fields on one line), and 248 lack `endLine`.

## Design

### 1. A cache of adapter output, for start-up only

The cache serves one purpose: a fast start when an agent opens a session.
`acu extract`, `scripts/check.sh` and `acu studio` never use it unless
asked, so a change to an adapter always shows in the count snapshots.

#### Where it lives

`$XDG_CACHE_HOME/acu/` (on macOS `~/Library/Caches/acu/`, on Windows
`%LOCALAPPDATA%\acu\cache\`), one folder per `atlas.yaml`. The folder name
hashes the canonical path, with case folded on Windows and macOS. Nothing
lands in the repository, and a read-only checkout still works.
`acu cache clean` deletes every entry; `acu cache clean -c atlas.yaml`
deletes one project's.

#### What an entry holds

1. One adapter's output document for one `languages` entry.
2. The commit that `HEAD` named at extraction.
3. A **fingerprint**, which must match exactly for a hit:
   - `acu`'s own executable: size and modification time;
   - the resolved adapter command: executable path, size and modification
     time; for an adapter that runs from source inside this repository,
     the `git ls-files -s` output of its folder plus the hashes of its
     changed files; for the TypeScript adapter, also the `version` in the
     `package.json` of the `typescript` package it loads;
   - the toolchain: `go env GOVERSION` run from the cache folder with
     `GOTOOLCHAIN=local`, plus the `go` and `toolchain` lines of `go.mod`;
     `node --version`; `python3 --version`; the Rust nightly name. No
     fingerprint step may download anything;
   - a short list of environment variables per adapter, such as `GOFLAGS`,
     `GOOS`, `GOARCH`, `GOWORK`, `CGO_ENABLED`, `NODE_OPTIONS`, and every
     `ACU_ADAPTER_*`;
   - the language entry and its entry-point plugins from `atlas.yaml`;
   - the content hash of each dependency file, ignored or not: `go.mod`,
     `go.sum`, `go.work`; `package.json`, the lock file,
     `node_modules/.package-lock.json`, each `tsconfig*.json`;
     `pyproject.toml`; `Cargo.toml`, `Cargo.lock`.
4. A **manifest**: path, size, modification time and git blob hash of each
   file under the language's root at extraction time.
   - Tracked, unchanged files take their hash from `git ls-files -s`.
   - Changed and untracked files (from
     `git status --porcelain=v2 -z --untracked-files=all`) take theirs
     from `git hash-object --stdin-paths`.
   - `acu` keeps a table of hashes by path, size and modification time, so
     a file that has not changed never gets hashed twice. Hashing 10,700
     untracked files took 361 ms; the table keeps a second start under
     0.2 s.
   - A file whose modification time lies within 2 s of the moment `acu`
     read it counts as unsure, and gets hashed again next time (git's rule
     for "racy" files). This covers coarse clocks on FAT, SMB and NFS.

#### How `acu` uses it

| Command | Default | Fresh hit | Stale hit | Miss |
| --- | --- | --- | --- | --- |
| `acu mcp -c`, `acu serve -c` | cache on | load | load, mark changed files | run adapters, store |
| `acu query` (item 4) | cache on | load | load, mark changed files | fail; `--extract` runs the adapters |
| `acu extract` | cache off | — | — | run adapters; `--cache` stores |
| `acu studio`, `scripts/check.sh` | cache off | — | — | run adapters |

1. A **fresh hit**: the fingerprint matches, `HEAD` matches, and the
   manifest equals the current tree.
2. A **stale hit**: the fingerprint and `HEAD` match, and at most 50 files,
   or 5 % of the manifest if more, differ. `acu` loads the map and records
   the changed set (item 5). It prints the count and the command that
   extracts again.
3. Anything else counts as a miss: another `HEAD` (such as after
   `git checkout`), another fingerprint, or more changed files.
4. When several entries qualify, `acu` loads the one with the fewest
   changed files.
5. `--no-cache` turns the cache off for any command.
6. `acu` writes an entry to a temporary file and renames it into place. It
   keeps the newest three entries per language and prunes under a lock
   file, so two processes cannot delete each other's entries.
7. A cache folder that `acu` cannot write produces one message and no error.

Known limits, stated in `docs/mcp.md`:

1. Inputs outside the language's root, such as a Go `replace ../x` or a
   `tsconfig` that `extends` a parent file, escape the manifest.
2. An edit inside a git submodule escapes it too; only the submodule's
   commit counts.
3. `--no-cache` covers both.

This cache stays local. The hosted service in
[`live-service.md`](live-service.md) needs per-commit keys and a split
config; that plan keeps its own item.

### 2. The `grep` tool

| Parameter | Meaning |
| --- | --- |
| `query` | The text to find. Literal unless `regex` holds true. At most 1,000 characters. |
| `regex` | Read `query` as a regular expression in Rust `regex` syntax. |
| `case` | `true` for a case-sensitive search. Default `false`. |
| `paths` | Glob patterns that limit the files, such as `src/**/*.rs`. |
| `mapped_only` | `true` keeps only hits in files that the map covers; it drops tests, examples, docs and configs. Default `false`. |
| `page` | The page, as in the other tools. |

#### Which files

At each call, `acu` lists files with
`git ls-files -z --cached --others --exclude-standard` under each root, so
new files count.

1. It skips hidden paths and files over 2 MB, as `read_source` does.
2. It skips a file with a NUL byte in its first 8 KB. Only `grep` has this
   rule.
3. It stops after 200 MB of text per call, and says so.

#### Labels

Each hit gets the first label that applies:

1. **Symbol.** The smallest span that holds the line. When several symbols
   share that span, the label names the first by ID and the count of the
   rest. A missing `endLine` counts as `line`.
2. **Doc.** The hit sits in the block of non-blank lines directly above a
   symbol's first line, at most 40 lines, and its text appears in that
   symbol's `doc.raw` or starts one of its `annotations`. The text check
   stops a `var (` line or an import from passing as the next symbol's doc.
   The hit then joins that symbol's group, marked `(doc)`.
3. **Section.** For a file ending in `.md`, `.markdown`, `.rst`, `.txt` or
   `.adoc`: the nearest earlier line that starts with one to six `#` and a
   space, or that the next line underlines with `=`, `-`, `~`, `^` or `*`.
4. **Heading.** For any other file: the nearest earlier line with less
   indentation (tabs count as 4 spaces) that does not start with a closing
   bracket or a comment mark, and whose block still runs at the hit. A
   block still runs when no non-blank line at its indentation or less comes
   between it and the hit. The search climbs to column 0. The label shows
   the outermost heading; each hit line names the innermost one by line
   number, as `[in 203]`.
5. **File.** None of the above.

A file in the changed set (item 5) gets only labels 3 to 5, with the note
`(changed since the map)`. Old spans would put a hit under the wrong
function.

#### Order and shape

Groups with symbol labels come first, by path and line. The rest follow, by
path and line. One heading line opens each group:

```text
Matches for "405": 22 lines in 4 files, page 1 of 1

symbol go:github.com/go-chi/chi/v5#methodNotAllowedHandler — mux.go:532-540
  529 (doc): // methodNotAllowedHandler is a helper function to respond with a 405,
  537: w.WriteHeader(405)
symbol go:github.com/go-chi/chi/v5#Context.methodsAllowed — context.go:77
  77: methodsAllowed   []methodTyp // allowed methods in case of a 405
…
mux_test.go — heading 435: func TestMuxNestedMethodNotAllowed(t *testing.T) {
  441: w.WriteHeader(405)  [in 440]
  442: w.Write([]byte("root 405"))  [in 440]
…
_examples/rest/go.sum — file
  7: gopkg.in/check.v1 v0.0.0-20161208181325-20d25e280405/go.mod h1:…
Next: call symbol or read_source with an ID or path from the list.
```

The hits and spans come from the chi map and prototype 2's output.
Prototype 2 still gives a doc hit its own group; the example merges it into
its symbol's group, as rule 2 says.

1. A line shows at most 140 characters.
2. A page holds at most 40 hit lines.
3. The scan stops after 2,000 hits and says so.
4. A regular expression that fails to compile, or exceeds the `regex`
   crate's size limit (set to 1 MB), returns an `acu:` error. The `regex`
   crate runs in linear time, so no query can run away.

### 3. `read_source` and the file list

`read_source` takes the list of tracked files once, at load
(`Sources::new`). With this plan it lists files as `grep` does, at most
once per second, so a file the agent creates becomes readable. This widens
access to untracked files that git does not ignore, such as a local
`dump.sql`; see "Ask the maintainer first".

### 4. A command-line form

`acu query <tool> [args] -c atlas.yaml` runs one read tool and prints its
text to standard output, for an agent that has a shell but no MCP client:

```sh
acu query grep -c atlas.yaml "session token"
acu query symbol -c atlas.yaml Mux.Get
```

It loads the cached map, fresh or stale. On a miss it fails with an `acu:`
message that names `--extract`. Start-up costs about 20 to 100 ms, against
7 to 13 ms for one ripgrep run. The gain lies in the labels, which save the
agent the file reads that would follow a bare `grep`.

### 5. Changes after extraction

1. A long-lived server (`acu mcp`, `acu serve`) checks for changes at most
   once per second, before a read tool runs. It compares size and
   modification time with the manifest, lists files again, and hashes only
   the files that differ or that count as unsure.
2. The changed set holds changed, new and deleted files. It grows until the
   next extraction; it never shrinks.
3. Each read tool marks what rests on the changed set:

   | Tool | Mark |
   | --- | --- |
   | `search` | Drops symbols of deleted files. Marks a symbol in a changed file `(changed since the map)`. |
   | `symbol`, `read_source` by ID | Adds `(file changed since the map; lines may have moved)`. |
   | `neighbours` | Marks each edge whose source or target lies in a changed file. An edge that a deleted file held disappears. |
   | `path`, `trace` | Mark each step that passes through a changed file. |
   | `grep` | As in item 2. |
   | `overview` | Lists the changed files, and names the command that extracts again. |

4. This plan adds no `refresh` tool. An extraction runs build scripts and
   takes up to 21 s, so it needs the studio's trust step and a job model.
   That stays future work.

## Ask the maintainer first

1. **`regex` as a direct dependency of `cli`.** `Cargo.lock` already holds
   it through `globset`, so the build gains no new crate. AGENTS.md still
   asks first for a runtime dependency.
2. **Writing to the user's cache folder.** `acu` writes nothing outside the
   output path today. Maps of private code would stay there until
   `acu cache clean` runs.
3. **`read_source` on untracked files.** Item 3 lets the read tools open
   files that git does not track but does not ignore.
4. **The heading and section rules.** They read indentation and plain-text
   heading marks, not syntax. A wrong label can mislead; the evaluation
   measures how often.

## What this plan leaves out

1. **Embeddings.** They need a model at run time: a large dependency or a
   network call. The exact tools may suffice; the evaluation decides.
2. **A database or trigram index.** The measurements show no need up to
   100 MB of text.
3. **A change to the data format.** The doc rule recovers what a
   `startLine` field would give, without a change in four places.
4. **A `refresh` tool** (item 5).

## Evaluation, before the build

Prototype 2 (ripgrep plus the label rules, in Python) serves the
evaluation before `acu` gains any code. Its labels match design item 2.

1. Write 12 questions per corpus project (chi, Cobra, Flask, Hono), three
   of each kind:
   - text: "Which function writes the 405 response?";
   - structure: "What calls `Mux.routeHTTP`?";
   - change: "Where would a new HTTP method get registered?";
   - not suited to `grep`: "How does the router pick a handler?"
2. Check each answer against the code first, and write it down.
3. Run an agent on each question five times in each of three setups:
   - A: shell tools only;
   - B: `acu mcp` as it stands, plus shell tools;
   - C: B plus the prototype `grep`.
4. Record, decided now: correct or not; tool calls; input and output
   tokens; wall time.
5. For each question, take the ratio of C's median to A's and to B's, for
   tool calls and for tokens. Report the geometric mean of the ratios over
   the 48 questions, with a 95 % bootstrap interval over questions.
6. Build items 2 to 4 only if all three hold:
   - the interval for tool calls, C against B, lies below 1;
   - the geometric mean for tokens, C against B, stays at or below 1;
   - C answers at least as many of the 240 runs correctly as A and as B.
7. Build item 1 whatever the result: it helps every use of `acu mcp`.
8. Publish the questions, answers, scripts and raw counts with the result.

## Work items

1. The evaluation, with prototype 2.
2. The cache (design item 1), with tests: fresh hit, stale hit, other
   `HEAD`, fingerprint mismatch, untracked folder, ignored lock file,
   racy modification time, a read-only cache folder, two processes that
   prune at once, `acu cache clean`.
3. The `grep` tool: its schema in `src/mcp/mod.rs`, a row in `mcp.md`, unit
   tests for each label rule (including code in a raw string, a
   multi-line decorator, a Go `var (` block, an RST underline), and checks
   in `tests/e2e/mcp.mjs` against facts of chi and Cobra.
4. The file list at call time for `read_source` (item 3).
5. `acu query` (item 4).
6. The changed-set marks (item 5).
