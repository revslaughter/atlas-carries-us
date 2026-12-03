# Plan: a fast code index for agents

This plan proposes how `acu` can give a coding agent fast, exact answers
about a repository: where a name lives, what uses it, and which function or
test holds a piece of text. It builds on the map and the MCP server that
exist today ([`mcp.md`](../mcp.md)).

Status: draft 2, after one review.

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
   Each hit names the symbol, test or section that holds it.
3. No answer misleads after the agent edits code. A label that may no
   longer hold gets dropped or marked.
4. No change to the data format, no database, no trigram index.

## Measurements

Release build, this container, warm file cache unless noted. The scripts
live outside the repository.

### Where the time goes now

| Step | chi (Go) | Cobra (Go) | Flask (Python) | Hono (TypeScript) |
| --- | --- | --- | --- | --- |
| `acu extract`, first run | 21.2 s | 1.9 s | 1.3 s | 7.4 s |
| `acu extract`, second run | 0.27 s | 0.29 s | 1.2 s | 7.8 s |
| `acu mcp -d atlas.json`, ready | 19 ms | — | — | 87 ms |
| `search` call | 0.7–1.1 ms | — | — | 1.6–2.7 ms |

The adapters set the cost. Loading a finished map takes milliseconds.

### Text search needs no index

A scan with the `regex` crate over text in memory took 20 ms for the Go
standard library (94 MB, 9,956 files), and under 2 ms for Hono. A trigram
index cut that to 1.6 ms but took 1.85 s and 46 MB to build. ripgrep over
the files git tracks takes 8 to 11 ms on chi, Flask and Hono.
`git ls-files --cached --others --exclude-standard` takes 4 ms on this
repository.

At these sizes a scan per call costs nothing next to an agent's turn. The
plan reads files at each call and keeps no text store.

### Labels: what holds each hit

A prototype ran ripgrep over the tracked files and labelled each hit from
the map. It tried three labels in order:

1. **Symbol:** the innermost symbol whose `location` span holds the line.
2. **Doc:** the line sits in a run of non-blank lines that ends at a
   symbol's first line. This catches doc comments and decorators, which sit
   above `location.line`.
3. **Heading:** for a line outside every span, the nearest earlier line with
   less indentation, and that line's own heading, up to column 0. Lines that
   start with a closing bracket or a comment mark do not count.

| Query | Hit lines | In mapped files | Symbol | Doc | Heading | File only |
| --- | --- | --- | --- | --- | --- | --- |
| chi `405` | 22 | 5 | 2 | 3 | 16 | 1 |
| Flask `/create` | 18 | 2 | 1 | 1 | 12 | 4 |
| Hono `Content-Type` | 458 | 54 | 47 | 7 | 404 | 0 |
| Cobra `unknown flag` | 17 | 0 | 0 | 0 | 16 | 1 |

Labelling took 1 to 22 ms on top of ripgrep.

Findings:

1. Only 18 to 28 % of tracked lines lie inside a mapped symbol. The maps
   leave out tests, examples and docs. A label from the map alone fails for
   most hits.
2. The doc rule recovers every doc-comment hit in the chi example.
3. The heading rule labels almost all other hits, such as
   `func TestMuxBasic(t *testing.T) {` or
   `def test_url_with_method(self, app, req_ctx):`. It uses indentation
   only, so it names no language.
4. All 4,181 symbol spans in the four maps nest; none cross. Some share one
   span (fields on one line), and 149 symbols lack `endLine`.

## Design

### 1. A cache of adapter output, for start-up only

The cache serves one purpose: a fast start when an agent opens a session.
It never makes `acu extract` skip an adapter unless asked.

#### Where it lives

`$XDG_CACHE_HOME/acu/` (on macOS `~/Library/Caches/acu/`, on Windows
`%LOCALAPPDATA%\acu\cache\`), one folder per canonical `atlas.yaml` path.
Nothing lands in the repository, and a read-only checkout still works.

#### What an entry holds

1. One adapter's output document for one `languages` entry.
2. A **fingerprint**, which must match exactly for a hit:
   - `acu`'s own build: its executable's size and modification time;
   - the resolved adapter command: the executable's path, size and
     modification time; for an adapter that runs from source inside this
     repository, the `git ls-files -s` output of its folder plus a hash of
     its changed files;
   - the toolchain: `go version`, `node --version`, `python3 --version`, or
     the Rust nightly name, as the adapter needs;
   - a short list of environment variables per adapter, such as `GOFLAGS`,
     `GOOS`, `GOARCH`, `GOWORK`, `CGO_ENABLED`, `NODE_OPTIONS`, and every
     `ACU_ADAPTER_*`;
   - the language entry and its entry-point plugins from `atlas.yaml`;
   - the content hash of each dependency file the adapter names, ignored or
     not: `go.mod`, `go.sum`, `go.work`; `package.json`, the lock file,
     `node_modules/.package-lock.json`, each `tsconfig*.json`;
     `pyproject.toml`; `Cargo.toml`, `Cargo.lock`.
3. A **manifest**: the git blob hash of each file under the language's root
   at extraction time. Tracked, unchanged files take their hash from
   `git ls-files -s`. Changed and untracked files (from
   `git status --porcelain=v2 -z --untracked-files=all`) take theirs from
   `git hash-object --stdin-paths`.

#### How `acu` uses it

| Command | Default | On a fresh hit | On a stale hit | On a miss |
| --- | --- | --- | --- | --- |
| `acu mcp -c`, `acu serve -c` | cache on | load | load, mark changed files | run adapters, store |
| `acu query` (item 4) | cache on | load | load, mark changed files | fail; `--extract` runs the adapters |
| `acu extract` | cache off | — | — | run adapters; `--cache` stores |
| `acu studio`, `scripts/check.sh` | cache off | — | — | run adapters |

1. A **fresh hit**: the fingerprint matches and the manifest equals the
   current tree.
2. A **stale hit**: the fingerprint matches, but some files differ. `acu`
   loads the map and records the changed set. Every read tool treats those
   files as changed (item 5). `acu` prints the count and the command that
   brings the map up to date.
3. A fingerprint mismatch counts as a miss. A stale map from another
   toolchain or adapter build never loads.
4. `--no-cache` turns the cache off for any command.
5. `acu` writes an entry to a temporary file and renames it into place.
   It keeps the newest three entries per language and prunes under a lock
   file, so two processes cannot delete each other's entries.
6. A cache folder that `acu` cannot write produces one message and no error.

Known limit: inputs outside the language's root, such as a Go
`replace ../x` or a `tsconfig` that `extends` a parent file, escape the
manifest. `acu` says so in `docs/mcp.md`; `--no-cache` covers that case.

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
| `tests` | `false` leaves out hits in files that hold no mapped symbol, such as tests. Default `true`. |
| `page` | The page, as in the other tools. |

#### Which files

At each call, `acu` lists files with
`git ls-files -z --cached --others --exclude-standard` under each root, so
new files count. It skips hidden paths and files over 2 MB, as
`read_source` does. It also skips a file with a NUL byte in its first
8 KB; that rule exists only here. It stops reading after 200 MB per call
and says so.

#### Labels

Each hit gets the first label that applies, as in the prototype:

1. **Symbol.** The smallest span that holds the line. Symbols that share
   that span get listed together. A missing `endLine` counts as `line`.
2. **Doc.** The hit sits in the block of non-blank lines directly above a
   symbol's first line, at most 40 lines.
3. **Heading.** The chain of less-indented lines above the hit, outermost
   first, each cut to 70 characters.
4. **File.** None of the above.

A file in the changed set (item 5) gets only labels 3 and 4, with the note
`(changed since the map)`. Old spans would put a hit under the wrong
function.

#### Order and shape

Hits in symbols and docs come first, in map order. Hits with heading and
file labels follow, by path. One heading covers each group:

```text
Matches for "405": 22 lines in 6 files, page 1 of 1

symbol go:github.com/go-chi/chi/v5#methodNotAllowedHandler — mux.go:532-540
  529 (doc): // methodNotAllowedHandler is a helper function to respond with a 405,
  537: w.WriteHeader(405)
symbol go:github.com/go-chi/chi/v5#Context.methodsAllowed — context.go:77
  77: methodsAllowed   []methodTyp // allowed methods in case of a 405
…
heading mux_test.go:16 func TestMuxBasic(t *testing.T) {
  203: if resp, body := testRequest(t, ts, "DIE", "/ping/1/woop", nil); body != "" || …
  204: t.Fatalf("expecting 405 status and empty body, got %d '%s'", resp.StatusCode, body)
file _examples/rest/go.sum
  7: gopkg.in/check.v1 v0.0.0-20161208181325-20d25e280405/go.mod h1:…
Next: call symbol or read_source with an ID or path from the list.
```

The example shows the shape. Its hits and spans come from the chi map and
the prototype's output.

1. A line shows at most 160 characters.
2. A page holds at most 40 hit lines.
3. The scan stops after 2,000 hits and says so.
4. A regular expression that fails to compile, or exceeds the `regex`
   crate's size limit (set to 1 MB), returns an `acu:` error. The `regex`
   crate runs in linear time, so no query can run away.

### 3. `read_source` and the file list

`read_source` takes the list of tracked files once, at load
(`Sources::new`). It should list files the same way `grep` does, at most
once per second, so a file the agent creates becomes readable.

### 4. A command-line form

`acu query <tool> [args] -c atlas.yaml` runs one read tool and prints its
text to standard output, for an agent that has a shell but no MCP client:

```sh
acu query grep -c atlas.yaml "session token"
acu query symbol -c atlas.yaml Mux.Get
```

It loads the cached map, fresh or stale. On a miss it fails with an `acu:`
message that names `--extract`. Start-up costs about 20 to 90 ms on top of
the query, against 8 to 11 ms for one ripgrep run. The gain lies in the
labels, which save the agent the file reads that would follow a bare
`grep`.

### 5. Changes after extraction

1. A long-lived server (`acu mcp`, `acu serve`) checks for changed files at
   most once per second, before a read tool runs. It compares the size and
   modification time of each manifest file, then hashes only the files that
   differ. On the Go standard library a stat of 10,700 files took 16 ms;
   once per second keeps that cost small.
2. The changed set grows; it never shrinks until a new extraction.
3. For a symbol in a changed file, `symbol`, `read_source` with a symbol ID,
   and `trace` add the note `(file changed since the map; lines may have
   moved)`.
4. `overview` lists the changed files, and names the command that extracts
   again.
5. This plan adds no `refresh` tool. An extraction runs build scripts and
   takes up to 21 s, so it needs the studio's trust step and a job model.
   That stays future work.

## Ask the maintainer first

1. **`regex` as a direct dependency of `cli`.** The lock file already holds
   it through `globset`, so the build gains no new crate. AGENTS.md still
   asks first for a runtime dependency.
2. **Writing to the user's cache folder.** `acu` writes nothing outside the
   output path today.
3. **The heading rule.** It reads indentation, not syntax. It names no
   language, but a wrong heading can mislead. The evaluation should check
   how often it misleads.

## What this plan leaves out

1. **Embeddings.** They need a model at run time: a large dependency or a
   network call. The exact tools may suffice; the evaluation decides.
2. **A database or trigram index.** The measurements show no need up to
   100 MB of text.
3. **A change to the data format.** The doc rule recovers what a
   `startLine` field would give, without a change in four places.

## Evaluation, before the build

The prototype (ripgrep plus the label rules) can serve the evaluation
before `acu` gains any code.

1. Write 12 questions per corpus project (chi, Cobra, Flask, Hono), three
   of each kind:
   - text: "Which function writes the 405 response?";
   - structure: "What calls `Mux.routeHTTP`?";
   - change: "Where would a new HTTP method get registered?";
   - not suited to `grep`: "How does the router pick a handler?"
2. Check each answer against the code first, and write the answer down.
3. Run an agent on each question five times in each of three setups:
   shell tools only; `acu mcp` as it stands; `acu mcp` with the prototype
   `grep`.
4. Record, decided now: correct or not; tool calls; input and output tokens;
   wall time.
5. Build items 2 to 4 only if the third setup cuts median tool calls or
   tokens by at least 20 % with no loss of correct answers. Build item 1
   whatever the result: it helps every use of `acu mcp`.

## Work items

1. The evaluation, with the prototype.
2. The cache (design item 1), with tests: fresh hit, stale hit, fingerprint
   mismatch, untracked folder, ignored lock file, a read-only cache folder,
   two processes that prune at once.
3. The `grep` tool: its schema in `src/mcp/mod.rs`, a row in `mcp.md`, unit
   tests for each label rule, and checks in `tests/e2e/mcp.mjs` against
   facts of chi and Cobra.
4. The file list at call time for `read_source` (item 3).
5. `acu query` (item 4).
6. The changed-file notes (item 5).
