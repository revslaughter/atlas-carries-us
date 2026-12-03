# Plan: a fast code index for agents

This plan proposes how `acu` can help a coding agent find its way around an
unfamiliar repository in fewer turns. The agent learns where a name lives,
what uses it, and which function, test or doc section holds a piece of text.
The plan builds on the map and the MCP server that exist today
([`mcp.md`](../mcp.md)).

Status: the maintainer approved the plan and its five "ask first" items.
Items 1, 2 and 5 exist, with the manifest of item 4. Items 3 and 6, and the
marks of item 4, wait for the evaluation. [`mcp.md`](../mcp.md) describes
what exists.

## What the build changed

The build follows the design below, with these differences:

1. **The manifest hashes content with FNV-1a**, not with git's blob hash.
   Each entry's own manifest serves as the table of known hashes, so `acu`
   reads a file only when its size or time changed, or when its time counts
   as unsure.
2. **A stale map carries one note on every answer**, such as
   `Note: 1 file changed since this map (shelf/core.py)`, in place of the
   marks per tool in item 4. The stale map shows only until the background
   run replaces it.
3. **`acu mcp -c` starts at once too**, from the cache or in text mode, not
   only `acu mcp` without a config. Its tool list holds the write tools from
   the start; they answer "still building" until the map arrives.
4. **A root that git ignores gets walked.** `git ls-files` lists nothing
   there, so the manifest and the read tools would see no files. The read
   tools walk only the folder that `acu mcp` starts in, never a root that
   `-d atlas.json` or a config implies.
5. **Pruning takes no lock file.** Each entry arrives through a rename, and
   a delete that finds no file counts as done.
6. **No `atlas.manifest.json` beside `acu extract`'s output yet.** It
   belongs to the marks of item 4.
7. **The wider read rules of item 3 wait with item 3.** `read_source` opens
   what it opened before, plus the files of a walk outside git.
8. **Answers name symbols by short keys.** `search` and `neighbours` print
   `Mux.Get` in place of `go:github.com/go-chi/chi/v5#Mux.Get` when that key
   leads back to one symbol. Each edge gives the file of the use, as
   `mux.go:282`, so the agent needs no further call to find it. On chi, five
   calls shrink from 10,363 to 8,271 characters (20 %).

Measured on chi against `rg -n`: the definition of `NewRouter` takes 216
characters from `search` and 7,725 from `rg`; its callers take 214 from
`neighbours` and 7,639 from `rg`. The fixed cost of the server (instructions
and tool list) comes to about 4,700 characters per session.

Measured on Hono: the first useful answer after a start drops from 9.2 s
(adapters run) to 0.13 s (fresh hit). A `touch` that changes no content
still gives a fresh hit.

## Problem

An agent that starts work in a repository spends its first turns on
orientation. It runs `ls`, `grep` and `cat`, and reads whole files to find
one function. Each turn costs seconds and tokens. The turn count matters far
more than the milliseconds inside one tool call.

`acu mcp` already answers structural questions (`search`, `symbol`,
`neighbours`, `path`, `trace`) in 1 to 3 ms. Four gaps keep it from serving
as an agent's first tool:

1. **It needs a config.** In a folder without `atlas.yaml`, `acu mcp` stops
   with `acu: read atlas.yaml: No such file or directory`. An unfamiliar
   repository has no config. A language without an adapter, such as C or
   Java, cannot have one, since `languages` needs at least one entry.
2. **It waits for the adapters.** `acu mcp -c` runs every adapter before it
   answers: 7.4 s for Hono, 21 s for chi on a first run.
3. **It cannot find text.** `search` reads names, IDs and first doc
   sentences only. For an error message, a string literal or a route, the
   agent falls back to `grep`. `grep` returns bare lines, so the agent then
   opens files to learn which function or test holds each line.
4. **Agents do not know to use it.** Nothing tells an agent the server
   exists, or why its tools beat the agent's built-in search.

## Goals

1. In any folder, with or without `atlas.yaml`, `acu mcp` answers its first
   call within 0.5 s.
2. One `grep` call answers "where does this text occur, and inside what".
   Each hit names the symbol, test or doc section that holds it. Over the
   evaluation's questions, the answers total at most 20 % more text than
   `grep -n` gives.
3. After the agent edits code, every answer that rests on a changed file
   carries a mark.
4. An agent that has the server uses it without a person's prompt.
5. No change to the data format, no database, no trigram index.

## Measurements

Release build, this container, warm file cache unless noted. The prototype
scripts live outside the repository; the evaluation publishes them.

### Where the time goes now

| Step | chi (Go) | Cobra (Go) | Flask (Python) | Hono (TypeScript) |
| --- | --- | --- | --- | --- |
| `acu extract`, first run | 21.2 s | 1.9 s | 1.3 s | 7.4 s |
| `acu extract`, second run | 0.27 s | 0.29 s | 1.2 s | 7.8 s |
| `acu mcp -d atlas.json`, ready | 19 ms | — | — | 87–96 ms |
| `search` call | 0.7–1.1 ms | — | — | 1.6–2.7 ms |

The adapters set the cost. Go's own build cache makes a second Go run fast;
TypeScript and Python gain no such help.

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

Three prototypes ran ripgrep over the tracked files and labelled each hit
from the map. Prototype 3 holds the rules of design item 3.

| Query | Hits | Symbol | Doc | Test | Section | Heading | None | Output vs `rg -n` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| chi `405` | 22 | 2 | 3 | 16 | 0 | 0 | 1 | 1.8 KB vs 1.6 KB |
| chi `Use` | 532 | 66 | 52 | 194 | 68 | 113 | 39 | 42.9 KB vs 43.2 KB |
| Flask `/create` | 18 | 1 | 1 | 0 | 10 | 4 | 2 | 1.5 KB vs 1.6 KB |
| Flask `application factory` | 12 | 1 | 0 | 0 | 11 | 0 | 0 | 1.3 KB vs 1.0 KB |
| Hono `Content-Type` | 458 | 47 | 3 | 226 | 0 | 178 | 4 | 50.1 KB vs 45.4 KB |
| Hono `getConnInfo` | 139 | 10 | 10 | 25 | 0 | 20 | 74 | 11.5 KB vs 11.5 KB |
| Cobra `unknown flag` | 17 | 0 | 0 | 16 | 1 | 0 | 0 | 1.7 KB vs 1.4 KB |
| **Total** | | | | | | | | **110.8 KB vs 105.7 KB (+5 %)** |

Labelling took 6 to 61 ms in Python on top of ripgrep. Both sizes cut each
line at 140 characters. Flask's map holds no tests, so its test hits fall
to the heading rule.

Findings:

1. Only 18 to 28 % of tracked lines lie inside a mapped symbol. A label
   from symbol spans alone fails for most hits.
2. The map's `tests` key names tests and their first lines: chi 142,
   Cobra 278, Hono 2,806 (Flask 0). A test name such as
   `TestMuxNestedMethodNotAllowed` labels a test hit better than an
   indentation heading.
3. A review checked the heading rule against the Go and Python parsers on
   every line outside the map: chi 6,432 right, 0 wrong; Cobra 7,275 right,
   92 wrong; Flask 5,329 right, 22 wrong. The wrong ones sit in raw strings
   that hold code and in multi-line decorator arguments.
4. Prototype 1 grouped hits by the full heading chain: 2.3 times the size
   of `rg -n` on Hono. One header per file, with a label line only where
   the label changes, brings the size down to that of `rg -n`.
5. All 4,181 symbol spans in the four maps nest; none cross. Some symbols
   share one span, and 248 lack `endLine`.

## Design

The items appear in build order.

### 1. Start in any folder

`acu mcp` and `acu query` (item 6) find their map in this order:

1. `-d atlas.json` or `-c atlas.yaml`, as today.
2. `atlas.yaml` in the current folder or `--root`.
3. Neither: `acu` runs the studio's language detection (`setup::detect`,
   `cli/src/studio/setup.rs:279`) and builds a config in memory from
   `setup::proposal`. It writes nothing to the repository.

#### Text mode first, map later

1. The server answers at once. `overview` (item 2), `grep` (item 3) and
   `read_source` work from the file list alone.
2. The adapters run in a background thread. When they finish, the map
   enters through `Live::install` (`cli/src/mcp/atlas.rs:139`), as in the
   studio.
3. Until then, `search`, `symbol`, `neighbours`, `path` and `trace` answer
   `acu: the map is still building (12 s so far); grep and read_source work
   now`.
4. A detected config with no language, such as a C repository, stays in
   text mode for good. The config schema keeps its form; text mode never
   assembles a map.

#### Trust

The adapters run the project's own build tools: Rust build scripts and
procedural macros, and Go's toolchain. The studio asks before it runs them
(`setup.rs:465-482`).

1. With a config that a person wrote, `acu` runs the adapters, as today.
2. Without one, `acu` runs them only with `--trust` (or `ACU_TRUST=1` in
   the client's config). Without it, the server stays in text mode, and
   `overview` says how to add `--trust`.

#### A folder outside git

Without git, `acu` walks the folder. It skips hidden folders,
`node_modules`, `target` and `vendor`, and stops at 200 MB of text.

### 2. Discovery: tell the agent

1. **Instructions.** The server's `INSTRUCTIONS` (`cli/src/mcp/mod.rs:32`)
   changes to say: call `overview` first; for text, call `grep` in place of
   a shell search, because each hit names its function, test or section;
   call `symbol` with a name from a `grep` header to read its docs.
2. **The `grep` description.** It says, in one sentence, what `grep` adds
   over the client's own search.
3. **A brief in `overview`.** Today `overview` depends on hand-written
   regions and a tour. It gains a part that needs no text from a person:
   - the README's title and first paragraph;
   - the top folders, with file counts by extension;
   - folders that hold tests;
   - with a map: the entry points, and the ten units with the most incoming
     edges.
4. **`acu agent-snippet`.** It prints two things to standard output and
   writes nothing: a paragraph for `AGENTS.md` or `CLAUDE.md` that names the
   server and its first calls, and the JSON entry for an MCP client config.

### 3. The `grep` tool

| Parameter | Meaning |
| --- | --- |
| `query` | The text to find. Literal unless `regex` holds true. At most 1,000 characters. |
| `regex` | Read `query` as a regular expression in Rust `regex` syntax. |
| `case` | `true` for a case-sensitive search. Default `false`. |
| `paths` | Glob patterns that limit the files, such as `src/**/*.rs`. |
| `mapped_only` | `true` keeps only hits in files that the map covers; it drops tests, examples, docs and configs. Default `false`. |
| `page` | The page, as in the other tools. |

#### Which files

At each call, `acu` uses the shared file list (item 4), so new files count.

1. It skips files over 2 MB, as `read_source` does.
2. It skips a file with a NUL byte in its first 8 KB.
3. It reads hidden files that git tracks, such as `.github/workflows/*`,
   and never an untracked hidden file or anything under `.git/`.
   `read_source` follows the same rule.
4. It stops after 200 MB of text per call, and says so.

#### Labels

Each hit gets the first label that applies:

1. **Symbol.** The smallest span that holds the line. When several symbols
   share that span, the label names the first by ID and the count of the
   rest. A missing `endLine` counts as `line`.
2. **Doc.** The hit sits in the block of non-blank lines directly above a
   symbol's first line, at most 40 lines, and its text appears in that
   symbol's `doc.raw` or starts one of its `annotations`. The hit joins
   that symbol's group, marked `(doc)`.
3. **Test.** The nearest test in the map's `tests` that starts at or above
   the hit in the same file, and whose block still runs at the hit.
4. **Section.** For a file ending in `.md`, `.markdown`, `.rst`, `.txt` or
   `.adoc`: the nearest earlier line that starts with one to six `#` and a
   space, or that the next line underlines with `=`, `-`, `~`, `^` or `*`.
5. **Heading.** For any other file: the nearest earlier line with less
   indentation (a tab counts as 4 spaces) that does not start with a
   closing bracket or a comment mark, and whose block still runs at the
   hit. The search climbs to column 0 and shows the outermost heading.
6. **None.**

A block still runs at the hit when no non-blank line at its indentation or
less lies between them.

A file in the changed set (item 4) gets only labels 4 to 6, with the note
`(changed since the map)`. Old spans would put a hit under the wrong
function.

#### Shape

Files with symbol hits come first, then the rest, each by path. One line
names each file. Under it, a label line opens each run of hits that share a
label. A symbol label shows the name that `symbol` accepts (the part of the
ID after `#`) and its lines. Prototype 3 gives this on chi (shortened):

```text
Matches for "405": 22 lines in 4 files, page 1 of 1

context.go
 symbol Context.methodsAllowed :77
  77: methodsAllowed   []methodTyp // allowed methods in case of a 405
mux.go
 symbol Mux.MethodNotAllowed :223-239
  222 (doc): // method is unresolved. The default handler returns a 405 with an empty body.
 symbol methodNotAllowedHandler :532-540
  529 (doc): // methodNotAllowedHandler is a helper function to respond with a 405,
  537: w.WriteHeader(405)
_examples/rest/go.sum
 (no label)
  7: gopkg.in/check.v1 v0.0.0-20161208181325-20d25e280405/go.mod h1:…
mux_test.go
 test 435: TestMuxNestedMethodNotAllowed
  441: w.WriteHeader(405)
  442: w.Write([]byte("root 405"))
…
Next: call symbol with a name from a label, or read_source with a path.
```

1. A line shows at most 140 characters.
2. A page holds at most 40 hit lines.
3. The scan stops after 2,000 hits and says so.
4. A regular expression that fails to compile, or exceeds the `regex`
   crate's size limit (set to 1 MB), returns an `acu:` error. The `regex`
   crate runs in linear time, so no query can run away.

### 4. Changes after extraction

#### The manifest

1. Every extraction records a manifest: path, size, modification time and
   git blob hash of each file under each language root. It leaves out
   `atlas.yaml`, the output file and the cache folder, so `acu`'s own
   writes never count as code changes.
2. `acu` takes the manifest before the adapters run, and again after.
   A file that differs between the two counts as changed at once; an edit
   during a 21 s run cannot pass as fresh.
3. Tracked, unchanged files take their hash from `git ls-files -s`.
   Changed and untracked files (from
   `git status --porcelain=v2 -z --untracked-files=all`) take theirs from
   `git hash-object --stdin-paths`.
4. `acu` keeps a table of hashes by path, size and modification time, so an
   unchanged file never gets hashed twice. Hashing 10,700 untracked files
   took 361 ms; the table keeps a second start small.
5. A file whose modification time lies within 2 s of the moment `acu` read
   it counts as unsure, and gets hashed again next time (git's rule for
   "racy" files). This covers coarse clocks on FAT, SMB and NFS.
6. `acu extract -o atlas.json` writes the manifest beside the output, as
   `atlas.manifest.json`, so `-d atlas.json` can use it.

#### The changed set

1. A long-lived server checks at most once per second, before a read tool
   runs. One listing serves both `grep` and `read_source`. It compares size
   and modification time with the manifest, and hashes only the files that
   differ or count as unsure.
2. The changed set holds changed, new and deleted files. It grows until the
   next extraction.
3. Each read tool marks what rests on the changed set:

   | Tool | Mark |
   | --- | --- |
   | `search` | Drops symbols of deleted files. Marks a symbol in a changed file `(changed since the map)`. |
   | `symbol`, `read_source` by ID | Adds `(file changed since the map; lines may have moved)`. |
   | `neighbours` | Marks each edge whose source or target lies in a changed file. An edge from a deleted file disappears. |
   | `path`, `trace` | Mark each step that passes through a changed file. |
   | `grep` | As in item 3. |
   | `overview` | Lists the changed files, and names the command that extracts again. |

4. Without a manifest (an old `atlas.json`), `overview` says that `acu`
   cannot tell what changed.

#### In the code

1. The changed set cannot live in `Snapshot`: each write replaces the
   snapshot (`atlas.rs:465`), and `Live::install` replaces the whole
   `Atlas`. It lives on `Atlas`, in two parts:
   - a `RwLock<Arc<Changes>>` that read tools clone at the start of a call;
   - a `Mutex<()>` that one caller takes with `try_lock` to run the
     once-per-second check. Other callers use the last `Changes` and never
     wait behind the scan.
2. `Sources.tracked` (`read.rs:1157-1161`) moves into `Changes`, so the
   file list and the changed set come from one listing.
3. The read functions take a `View { snap, changes }` in place of
   `&Snapshot`. About eight functions in `read.rs` change signature.
4. A write tool reassembles from the run in memory. The changed set stays,
   since the code did not change.

### 5. A cache of adapter output

The cache shortens the next start in the same folder. The first start in a
new repository gains nothing from it; item 1 covers that start.

#### Where it lives

`$XDG_CACHE_HOME/acu/` (on macOS `~/Library/Caches/acu/`, on Windows
`%LOCALAPPDATA%\acu\cache\`), one folder per project. The folder name
hashes the canonical path of the project root, with case folded on Windows
and macOS. `acu cache clean` deletes every entry;
`acu cache clean --root <folder>` deletes one project's.

#### What an entry holds

1. One adapter's output document for one `languages` entry, and its
   manifest (item 4).
2. A **fingerprint**, which must match exactly:
   - `acu`'s own executable: size and modification time;
   - the resolved adapter command: executable path, size and modification
     time; for an adapter that runs from source inside this repository,
     the `git ls-files -s` output of its folder plus the hashes of its
     changed files; for the TypeScript adapter, also the `version` in the
     `package.json` of the `typescript` package it loads;
   - the toolchain: `go env GOVERSION` run from the cache folder with
     `GOTOOLCHAIN=local`, plus the `go` and `toolchain` lines of `go.mod`;
     `node --version`; `python3 --version`; the Rust nightly name. No
     fingerprint step may download anything. Each step took about 6 ms;
   - a short list of environment variables per adapter, such as `GOFLAGS`,
     `GOOS`, `GOARCH`, `GOWORK`, `CGO_ENABLED`, `NODE_OPTIONS`, and every
     `ACU_ADAPTER_*`;
   - the language entry and its entry-point plugins from the config;
   - the content hash of each dependency file, ignored or not: `go.mod`,
     `go.sum`, `go.work`; `package.json`, the lock file,
     `node_modules/.package-lock.json`, each `tsconfig*.json`;
     `pyproject.toml`; `Cargo.toml`, `Cargo.lock`.

#### How `acu` uses it

1. A **fresh hit**: the fingerprint matches and the manifest equals the
   current tree.
2. A **stale hit**: the fingerprint matches, and at most max(50, 5 % of the
   manifest) files differ. A commit alone changes nothing here: the
   manifest compares file contents, not `HEAD`. For a submodule, a new
   commit counts as a change to every file in it.
3. Anything else counts as a miss. When several entries qualify, `acu`
   takes the one with the fewest changed files.

| Command | Default | Fresh hit | Stale hit | Miss |
| --- | --- | --- | --- | --- |
| `acu mcp` | cache on | load | load, with the changed set | text mode, adapters in the background |
| `acu query` | cache on | load | load, with the changed set | text mode; `--extract` waits for the adapters |
| `acu serve -c` | cache on | load | miss | run adapters |
| `acu extract` | cache off | — | — | run adapters; `--cache` stores |
| `acu studio`, `scripts/check.sh` | cache off | — | — | run adapters |

`acu serve` loads only fresh hits, because its viewer shows no marks and
people edit regions there. `acu extract`, the studio and the checks never
read the cache, so a change to an adapter always shows in the count
snapshots.

Other rules:

1. `--no-cache` turns the cache off for any command.
2. `acu` writes an entry to a temporary file and renames it into place. It
   keeps the newest three entries per language and prunes under a lock
   file.
3. A cache folder that `acu` cannot write produces one message and no
   error.
4. Inputs outside the language's root, such as a Go `replace ../x` or a
   `tsconfig` that `extends` a parent file, escape the manifest.
   `docs/mcp.md` says so; `--no-cache` covers it.

This cache stays local. The hosted service in
[`live-service.md`](live-service.md) needs per-commit keys and a split
config; that plan keeps its own item.

### 6. A command-line form

`acu query <tool> [args]` runs one read tool and prints its text to
standard output, for an agent that has a shell but no MCP client:

```sh
acu query grep "session token"
acu query symbol Mux.Get
```

It finds its map as `acu mcp` does (item 1). On a cache miss it answers in
text mode, and `--extract` makes it wait for the adapters. Start-up costs
about 20 to 100 ms with a cached map, against 7 to 13 ms for one ripgrep
run. The gain lies in the labels, which save the reads that follow a bare
`grep`.

## Ask the maintainer first

The maintainer approved all five items below on 2026-12-03.

1. **Start without a config, and `--trust`.** Item 1 adds a mode in which
   `acu` maps a folder that no person configured, and a flag that lets it
   run the project's build tools without the studio's prompt.
2. **`regex` as a direct dependency of `cli`.** `Cargo.lock` already holds
   it through `globset`, so the build gains no new crate. AGENTS.md still
   asks first for a runtime dependency.
3. **Writing to the user's cache folder.** `acu` writes nothing outside the
   output path today. Maps of private code would stay there until
   `acu cache clean` runs.
4. **Wider read rules.** Item 3 lets the read tools open untracked files
   that git does not ignore, such as a local `dump.sql`, and hidden files
   that git tracks.
5. **The heading, section and test rules.** They read indentation and
   plain-text heading marks, not syntax. A wrong label can mislead; the
   evaluation measures how often.

## What this plan leaves out

1. **Embeddings.** They need a model at run time: a large dependency or a
   network call. The exact tools may suffice; the evaluation decides.
2. **A database or trigram index.** The measurements show no need up to
   100 MB of text.
3. **A change to the data format.** The doc rule recovers what a
   `startLine` field would give.
4. **A `refresh` tool.** An extraction runs build tools and takes up to
   21 s, so it needs the trust rule and a job model first.
5. **Marks in the viewer.** `acu serve` avoids stale maps instead.

## Evaluation

The evaluation decides whether items 3, 4 and 6 get built. Items 1, 2 and 5
help every use of `acu mcp`, so they go ahead in any case, and item 1 must
exist before the evaluation can run on a repository without a config.

### Setup

1. **Harness.** Claude Code in headless mode (`claude -p` with JSON
   output), which reports tokens and turns. One model, named in the
   results, for every run.
2. **Setups.**
   - A: the client's built-in tools only (Read, Grep, Glob, Bash).
   - B: A plus `acu mcp` with item 1, started with `--trust`.
   - C: B plus `grep`. Before item 3 exists, a small MCP wrapper serves
     prototype 3 as that tool.
3. **Repositories.** chi, Cobra, Flask and Hono, plus one public repository
   created after the model's training cutoff, so that the agent cannot
   answer from memory. No repository gets an `atlas.yaml`.
4. **Questions.** Ten per repository, in four kinds:
   - text: "Which function writes the 405 response?";
   - structure: "What calls `Mux.routeHTTP`?";
   - change: "Where would a new HTTP method get registered?";
   - not suited to `grep`: "How does the router pick a handler?"
5. **Answers.** Before any run, a person writes each answer as a set of
   files and symbols, plus a short rubric for the "how" questions. A script
   grades the sets. A judge model grades the rubric questions, and a person
   checks one in five of its grades.

### Runs and budget

1. **Pilot:** one repository, ten questions, three setups, one run each:
   30 runs. It sizes the token cost.
2. **Full run:** five repositories, ten questions, three setups, three runs
   each: 450 runs. At about 50,000 tokens a run, that comes to about
   22 million tokens. The pilot's real figure replaces this guess before
   the full run starts.
3. Wall time for B and C includes the start in item 1; every setup step
   counts.

### Decision rule, fixed now

For each question, take the ratio of C's median to B's, and of C's to A's,
for tool calls and for tokens. Report the geometric mean over the 50
questions, with a 95 % bootstrap interval over questions. Build items 3, 4
and 6 only if all three hold:

1. the interval for tool calls, C against B, lies below 1;
2. the geometric mean for tokens, C against B, stays at or below 1;
3. C answers at least as many runs correctly as A and as B.

Items 3 and 4 ship together, since `grep` labels in a changed file need
the marks to stay safe. Publish the questions, answers, scripts and raw counts
with the result.

## Work items

1. Item 1, start in any folder: detection, text mode, background
   extraction, `--trust`, the walk without git. Tests: a folder with no
   config, a C-only folder, a folder outside git, a call during extraction.
2. Item 2, discovery: `INSTRUCTIONS`, the brief in `overview`,
   `acu agent-snippet`.
3. The evaluation pilot, with prototype 3 behind an MCP wrapper.
4. Item 5, the cache, with the manifest of item 4. Tests: fresh hit, stale
   hit, a commit with no file change, fingerprint mismatch, untracked
   folder, ignored lock file, racy modification time, an edit during
   extraction, a read-only cache folder, two processes that prune at once,
   `acu cache clean`.
5. The full evaluation.
6. If it passes: items 3 and 4, `grep` with the changed-set marks. Unit
   tests for each label rule, including code in a raw string, a multi-line
   decorator, a Go `var (` block and an RST underline; checks in
   `tests/e2e/mcp.mjs` against facts of chi and Cobra; a row in `mcp.md`.
7. If it passes: item 6, `acu query`.
