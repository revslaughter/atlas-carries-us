# Plan: the standard issues for a new adapter

This plan splits the work on a language adapter into small issues. Each issue
becomes one work package (WP), one branch and one pull request. Read
[`docs/adapters.md`](../adapters.md) first: it lists the files that an
adapter needs.

## Why several issues

The C#, PHP and C++ adapters each arrived in one pull request (#78, #79, #82).
Each added 6,000 to 10,000 lines, the golden file left out. Each got four or
five reviews that asked for changes, and each ended with an overruled review.
The PHP adapter also got 15 blocking issues. Six of them concern types and
calls, and five concern framework routes and hooks. Those parts get their own
issues here.

## The set

| Step | Issue | Waits for | Model, effort | L2 |
| --- | --- | --- | --- | --- |
| 1 | Design record | nothing | opus, extra high | yes |
| 2 | Skeleton | 1 | sonnet, high | no |
| 3 | Symbols | 2 | sonnet, high | no |
| 4 | Docs | 3 | sonnet, medium | no |
| 5 | Types and calls | 4 | opus, high | yes |
| 6 | Tests | 5 | sonnet, medium | no |
| 7 | Entry points, one issue for each framework | 5 | sonnet, medium | no |
| 8 | Proof on real code | 6 and every 7 | sonnet, high | yes |
| 9 | Release | 8 | opus, high | yes |

Steps 1 to 5 run in order, because each one changes the output of the step
before. Step 6 and every step 7 can run at the same time.

## Rules for every issue

1. **Merge into `main`.** An unfinished adapter works in a build from source.
   It stays out of the release until step 9.
2. **Keep a pull request under about 1,500 added lines.** Leave golden files,
   lock files and submodules out of the count. When a step needs more, stop
   and propose a split.
3. **Give each step its own fixture.** Step `<step>` adds
   `adapters/<name>/testdata/<step>/` and
   `adapters/<name>/testdata/golden/<step>.json`. Steps 6 and 7 can then run
   together without a conflict in one shared golden file.
4. **Rewrite an earlier golden file only in steps 3 to 5.** Those steps add
   facts to every document. Read the diff, and explain it in the commit
   message.
5. **Count what the adapter cannot follow.** A construct that the adapter
   reads but cannot resolve adds to a counted note. The adapter never drops
   it in silence and never guesses.
6. **Collect limits in the pull request.** Steps 3 to 7 list their limits
   under "Limits" in the pull request body. Step 8 moves them into
   `docs/adapters/<name>.md`, so parallel steps do not share that file.
7. **Leave the schema and the viewer alone.** A need for a new field goes back
   as a contract change request.

## Who decides the design

One opus agent at extra high effort writes the design record. The maintainer
does not approve it. The layer-1 and layer-2 reviews check it, and it merges
through the normal gate.

`qizzical` knows the efforts `low`, `medium` and `high` only. Give the design
issue the label `effort:high`, and start its agent with the effort `xhigh`.

## The issue bodies

Replace `<name>` with the adapter's name, `<Language>` with the language, and
`<project>` with the corpus project. Replace each `<...>` before the issue
opens: the scripts read the paths in **Owned files** as they stand. Every
issue of an adapter can open at the start, because the dependencies hold the
later steps back. Step 1 then corrects the later issues, because the design
settles their paths and frameworks.

Every body also takes these criteria:

- [ ] Every new file opens with a comment that says what it holds, and every
      item has a doc comment (rule 8).
- [ ] The output stays sorted and deterministic (rule 6).
- [ ] `adapters/<name>/check.sh` and `scripts/check.sh` pass. Step 1 runs only
      `scripts/check.sh`.

### 1. Design record

**Goal.** Settle every choice that later steps depend on, before any code.

**Owned files**

- `docs/plans/phase-6-<name>.md`

**Acceptance criteria**

- [ ] The record names the reader (the compiler, type checker or parser), its
      exact version and licence, and at least one rejected option with the
      reason.
- [ ] A trial run of the reader on `<project>` supports the choice. The record
      gives the command, the time and the peak memory.
- [ ] The record sets a memory limit and a time limit for `<project>`.
- [ ] The record defines containers, units and the ID of each kind of symbol.
      It shows an ID for each case where two symbols share a name.
- [ ] The record lists each source construct that makes an edge, its other
      common forms, and the confidence of the edge.
- [ ] The record names the doc format, the test frameworks and the
      entry-point plugins, with the public documentation behind each rule.
- [ ] The record says how the adapter avoids running the code that it reads.
- [ ] The record lists the known limits and risks.
- [ ] The author checks the later issues against the record. The pull request
      body lists each correction that they need: paths, criteria, plugins, or
      a split of a step over the size limit.

**Out of scope.** Adapter code, the submodule, and any change to the schema.

### 2. Skeleton

**Goal.** Let `acu` start the adapter and draw containers and units.

**Owned files**

- `adapters/<name>/`
- `.github/workflows/adapter-<name>.yml`
- `corpus/<language>/<project>` and `.gitmodules`
- `examples/<project>/atlas.yaml`
- `docs/adapters/<name>.md`: the opening and the decisions

**Acceptance criteria**

- [ ] The adapter speaks protocol 1 and writes containers and units.
- [ ] Standard output holds the JSON document alone. A test makes the language
      runtime print a warning and still parses the output.
- [ ] A bad request, a wrong protocol number and an unknown plugin each exit
      non-zero, with a message that starts with the program's name (rule 7).
- [ ] `acu extract -c examples/<project>/atlas.yaml` finishes within the
      limits of the design record.
- [ ] The manifest names every planned plugin. Each plugin has its own source
      file, whose stub fails with a message that says the plugin does not
      work yet.
- [ ] The test harness compares one golden file for each fixture folder and
      validates it against the schema.
- [ ] The `Dockerfile`, `pins` and workflow pin every version (rule 10), and
      the workflow passes on this pull request.
- [ ] A file in the mapped project cannot run as code of the adapter. A test
      covers this.

**Out of scope.** Symbols, docs, edges, and the count snapshot.

### 3. Symbols

**Goal.** Write every symbol and member with a stable ID.

**Owned files**

- `adapters/<name>/`

**Acceptance criteria**

- [ ] Each kind of symbol in the design record appears in the `symbols`
      fixture, with its signature, modifiers and place.
- [ ] IDs come from qualified names (rule 4). A test proves that no two symbols
      of `<project>` share an ID.
- [ ] A second run on `<project>` gives the same bytes.
- [ ] An unreadable file adds a note and does not stop the run.

**Out of scope.** Doc text and edges.

### 4. Docs

**Goal.** Turn doc comments into blocks.

**Owned files**

- `adapters/<name>/`

**Acceptance criteria**

- [ ] The `docs` fixture covers every tag and inline form in the design record.
- [ ] `raw` keeps the comment as written.
- [ ] Every place that can hold a doc comment has a test, members and
      constructor parameters included.
- [ ] An unknown tag keeps its text.

**Out of scope.** Edges from links inside docs, unless the design record asks
for them.

### 5. Types and calls

**Goal.** Resolve the edges between symbols.

**Owned files**

- `adapters/<name>/`

**Acceptance criteria**

- [ ] Each construct in the design record's edge list has a named fact, and so
      has each of its other common forms.
- [ ] Every edge points from the user to the thing used (rule 4) and carries a
      confidence.
- [ ] A counted note covers each construct that the adapter cannot follow.
- [ ] The author picks 30 edges of `<project>` at random and checks each one
      against the source. The pull request lists them, with the errors found.
- [ ] The run on `<project>` still meets the limits of the design record.

**Out of scope.** Tests and entry points.

### 6. Tests

**Goal.** Link each test to the symbols that it uses.

**Owned files**

- The source and test files of test detection, by exact path
- `adapters/<name>/testdata/tests/`
- `adapters/<name>/testdata/golden/tests.json`

**Acceptance criteria**

- [ ] The `tests` fixture covers each test framework in the design record.
- [ ] A call through the test's own class or a helper still counts.
- [ ] A file that only looks like a test adds no test.

**Out of scope.** Entry points.

### 7. Entry points: `<framework>`

**Goal.** Show the entry points that `<framework>` declares.

**Owned files**

- The plugin's source file and its test file, by exact path
- `adapters/<name>/testdata/<framework>/`
- `adapters/<name>/testdata/golden/<framework>.json`

**Acceptance criteria**

- [ ] Each rule names the page of the framework's documentation that it
      follows.
- [ ] Named facts cover nested groups, prefixes, constants in place of
      literals, and handlers in each form that the framework accepts.
- [ ] A name that only resembles the framework's own adds no entry point.
- [ ] A route that the plugin cannot read in full adds a counted note.

**Out of scope.** Every other framework.

### 8. Proof on real code

**Goal.** Show that the map of a public project tells the truth.

**Owned files**

- `examples/<project>/` and `examples/lending-<name>/`
- `docs/adapters/<name>.md`
- `adapters/<name>/check.sh`: the count comparison

**Acceptance criteria**

- [ ] `examples/<project>/counts.json` holds the count snapshot, and `check.sh`
      compares it.
- [ ] The tour of `<project>` matches the source, and each step carries a
      `drafted` mark (rule 13).
- [ ] `docs/adapters/<name>.md` holds every limit from steps 3 to 7.
- [ ] The author looks at screenshots of the map in both themes.
- [ ] Each wrong fact found here becomes an issue or a fix in this pull
      request.

**Out of scope.** The release.

### 9. Release

**Goal.** Ship the adapter. Follow "Put an adapter into the release" in
`docs/adapters.md`. Issue #86 gives a full example of the body.

One release issue can cover several finished adapters.

## Planned adapters

The issues opened on 2026-12-29. GitHub holds their state.

| Adapter | Step 1 | Later steps | Difference from the set |
| --- | --- | --- | --- |
| C | WP-19 (#23) | WP-26 to WP-31 | The Clang adapter reads C++ already. Symbols and docs share one issue, and C needs no release issue. |
| Kotlin | WP-20 (#27) | WP-32 to WP-41 | Draft #83 holds a design record and code to draw on. |
| Swift | WP-14 (#28) | WP-42 to WP-51 | Draft #81 holds code to draw on. |
| Ruby | WP-18 (#29) | WP-52 to WP-63 | None. |

The release issues change the same files, so they run one at a time.
