# Adapters

An adapter reads code in one language and writes an Atlas Carries Us
document (see [`schema.md`](schema.md)). Each adapter lives in its own
language's ecosystem and runs as its own program, so it can use that
language's own compiler or type checker.

## Protocol 1

`acu` starts the adapter, writes one JSON request to its standard input, and
reads one JSON document from its standard output. Messages for people go to
standard error. A non-zero exit code means failure.

The request:

```json
{
  "protocol": 1,
  "repoRoot": "/abs/path/to/repository",
  "root": "/abs/path/to/the/folder/to/read",
  "include": ["internal/**"],
  "exclude": ["**/features/**"],
  "tests": [],
  "options": { "buildTags": ["grafeo"] },
  "entryPoints": [{ "plugin": "go-chi", "options": { "prefixes": [] } }]
}
```

`root` and `repoRoot` arrive as absolute paths in one form, so `root` starts
with `repoRoot`. On Windows, they arrive as plain drive paths, such as
`C:\work\repo`, without the `\\?\` prefix, as long as that form names the
same folder.

The rules for the reply:

1. Write `version`, `meta`, `containers`, `symbols` and `edges`, and, where
   found, `entryPoints` and `tests`. Leave `project`, `regions`, `layout` and
   `tour` to `acu`.
2. Write every path relative to `repoRoot`, with forward slashes.
3. Build IDs from qualified names, as `schema.md` section 3 describes, so they
   stay stable across runs.
4. Mark each container that the overview should draw as `"unit": true`.
5. Write the language's own words in `languageKind`.
6. Give each edge a `confidence`: `exact` when a type checker resolved it,
   `heuristic` when the adapter matched names, or when a framework's file
   convention implies the edge, such as a layout around a page.
7. Normalise doc comments into blocks and the inline subset. Keep the comment
   as written in `raw`.
8. Fail on an unknown entry-point plugin, with a message that names the known
   ones.
9. Keep the output deterministic: sort lists, so that a golden-file test can
   compare runs.

Each adapter also accepts flags for a run by hand; see its `-help`.

## Testing an adapter

1. A small fixture project inside the adapter's `testdata`, written to use
   every feature, with a golden file that the test compares byte for byte.
   After a deliberate change, `go test ./... -update` rewrites the Go
   adapter's golden file, and `npm run golden -w adapters/typescript` the
   TypeScript adapter's.
2. Schema validation of the fixture output.
3. Named facts: a short list of edges and entry points that must exist,
   written so that a failure reads as a sentence.
4. A public project from `corpus/`, with a count snapshot in
   `examples/<name>/counts.json` that CI compares on every run.

## Ship an adapter

A new adapter in this repository adds files, and changes no file that
another adapter owns. So several adapters can take shape at once. The work
on one adapter spans several issues, each with its own pull request;
[`plans/adapter-issues.md`](plans/adapter-issues.md) holds the standard set.
Together they add these files, where `<name>` names the adapter, such as
`kotlin`:

| File | Holds |
| --- | --- |
| `adapters/<name>/` | The adapter's source, its fixture in `testdata/`, its golden file and its tests ("Testing an adapter"). |
| `adapters/<name>/acu-adapter.json` | The manifest: what `acu` needs to know to run the adapter (below). |
| `adapters/<name>/check.sh` | The adapter's own checks (below). |
| `adapters/<name>/Dockerfile` | The adapter's toolchain image, in which CI runs `check.sh` (below). |
| `adapters/<name>/pins` | The adapter's pinned versions, one group per line (below). |
| `.github/workflows/adapter-<name>.yml` | The adapter's CI workflow (below). |
| `docs/adapters/<name>.md` | The adapter's decisions and limits ("Decisions per language"). |
| `examples/<project>/atlas.yaml`, `examples/<project>/counts.json` | The config for a public project, and its count snapshot. |
| `corpus/<language>/<project>` | That public project, as a git submodule. |

The submodule adds its entry to `.gitmodules`, the one shared file. Each
adapter adds its own lines there, so two such changes merge without a
conflict that needs a person.

### The manifest

`cli/build.rs` reads every `adapters/*/acu-adapter.json` when it builds
`acu`, and `acu` takes its plugin table, its launcher and its install hint
from them (`cli/src/adapter.rs`). The build fails with a message that names
both files when two manifests claim one plugin. The fields:

| Field | Holds |
| --- | --- |
| `$comment` | One sentence that says what the file holds. |
| `name` | The adapter's name, as `adapter:` in `atlas.yaml` gives it. It must equal the folder's name. |
| `title` | The adapter's name for people, such as `TypeScript`. |
| `plugins` | The built-in entry-point plugins, sorted. An entry in `atlas.yaml` with one of them needs no `adapter:`. The build fails when two manifests name the same plugin. |
| `program` | The program's name in a release, such as `acu-adapter-go`. |
| `env` | Optional. Variables that `acu` sets on every run of the adapter, whatever program runs it. |
| `dev` | Optional. How `acu` runs the adapter from its source in this repository (next table). |
| `hint` | How to install the program, for the message when `acu` finds none. |

`dev` holds:

| Field | Holds |
| --- | --- |
| `marker` | A file or folder in the adapter's folder that shows the source sits there, such as `go.mod`. |
| `command` | The program and its arguments, such as `["go", "run", "./cmd/acu-adapter-go"]`. |
| `cwd` | Optional. The folder to run the program in. |
| `env` | Optional. Variables for the program, such as `{"PYTHONPATH": "{dir}"}`. |
| `built`, `build` | Optional, together. A file that a build step makes, relative to the adapter's folder, and the command that makes it. Without the file, `acu` stops and names the command. |

In `command`, `cwd` and `env`, a value of `{dir}` or one that starts with
`{dir}/` names the adapter's folder. `adapters/go/acu-adapter.json` shows a
whole manifest.

### The checks

`adapters/<name>/check.sh` runs the adapter's format check, its lints and
its tests, the golden file and the schema validation included. It starts
in any folder: it moves to its own folder first. `scripts/check.sh` runs
each `adapters/*/check.sh` in the folders' sorted order, and skips a folder
without one. It also skips a folder that has its own `Dockerfile`: the
shared toolchain image lacks that adapter's tools, and the adapter's own
workflow runs its `check.sh` in its own image. `scripts/check.sh
--all-adapters` runs those scripts too, on a machine that has the tools.
The script also maps the adapter's corpus project and compares the count
snapshot, because `scripts/check.sh` maps only the examples of the first
four adapters. It fetches the submodule itself
(`git submodule update --init --depth 1 corpus/<language>/<project>`).

### The toolchain image

`adapters/<name>/Dockerfile` builds an image that holds the tools that
`check.sh` needs. CI builds it with the repository's root as its context.
`check.sh` maps the corpus project with `acu`, so the image also builds
`acu` from the repository, with stable Rust.
Name each base image in an `ARG <NAME>_IMAGE=` line, pinned by tag and
digest; `scripts/check-pins.sh` fails on an image there without a digest.

### The pins

`adapters/<name>/pins` lists the versions that two or more files pin, one
group per line: the group's name, then pairs of a file and a pattern.
`scripts/check-pins.sh` reads the value from each file and fails when the
values of a group disagree. A pattern takes `sed -E` syntax, matches a whole
line from `^` to `$`, and captures the version in its first group. No part
holds a space; write `[[:space:]]` in a pattern. A line that starts with `#`
holds a comment. For example, the image tag in the Dockerfile and the JDK
version for builds outside it:

```text
# The JDK: the toolchain image and .java-version agree.
JDK adapters/kotlin/Dockerfile ^ARG[[:space:]]JDK_IMAGE=.*:([0-9.]+)-jdk@.*$ adapters/kotlin/.java-version ^([0-9.]+)$
```

### The workflow

`.github/workflows/adapter-reusable.yml` builds the adapter's toolchain
image and runs its `check.sh` in it. The adapter's own workflow calls it,
with a path filter on the adapter's files:

```yaml
# Checks the Kotlin adapter in its own toolchain image.
name: Adapter kotlin

on:
  push:
    branches: [main]
    paths: ["adapters/kotlin/**", "examples/kotlin-*/**", "schema/**"]
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
    paths: ["adapters/kotlin/**", "examples/kotlin-*/**", "schema/**"]

permissions:
  contents: read

jobs:
  check:
    uses: ./.github/workflows/adapter-reusable.yml
    with:
      adapter: kotlin
```

Like `ci.yml`, the reusable workflow skips a draft pull request. Give each
`uses:` of another action the version that the other workflows use;
`scripts/check-pins.sh` fails on a second version.

### Next steps

These files make the adapter work inside this repository and in CI. A later
change puts it into the release ("Put an adapter into the release"), and
may move its checks into the shared toolchain image.

Some code still names the four first adapters: the toolchain stamp in
`cli/src/cache.rs`, the language detection in `cli/src/studio/setup.rs`
and `cli/src/mcp/start.rs`, and `RESTRICTED_ADAPTERS` in
`cli/src/studio/setup.rs`. A new adapter works without them, but gets no
toolchain stamp and no detection, and stays off in restricted mode, until a
later change adds it there.

## Put an adapter into the release

Users get `acu` in three forms: a release archive for each platform, the
container image, and the GitHub Action, which runs the image
([`install.md`](install.md), [`github-action.md`](github-action.md)). All
three come from the `Dockerfile`, so an adapter reaches users through
these changes to shared files:

1. **The `build` stage.** Write the adapter's program to `/out` as
   `acu-adapter-<name>`, with `.exe` on Windows. The stage runs on the
   build machine's platform and builds for `TARGETOS` and `TARGETARCH`, so
   cross-compile; never run a step under emulation. Choose the form that
   fits the language:
   1. A compiled program, as Go and Rust do: one file per platform.
   2. A Node package in a folder `acu-adapter-<name>/`, as the TypeScript
      adapter does: `acu` runs the entry point from its `bin` field with
      `node`.
   3. A file with a `#!` line, as the Python adapter does with one zip
      application. Windows reads no `#!` line, so there the Python adapter
      takes the name `acu-adapter-python.pyz`, which `acu` runs with Python.
   4. A jar `acu-adapter-<name>.jar`, as the Java adapter does: `acu` runs
      it with `java -jar`.
   5. A folder `acu-adapter-<name>/` that holds `acu-adapter-<name>.dll`, as
      the C# adapter does (`acu` runs that file with `dotnet`), or a
      `__main__.py`, as the C++ adapter does (`acu` runs the folder with
      Python). Take the Python folder in place of a zip application when
      another program reads the adapter's files from the disk.

   Forms 4 and 5 are the same on every platform. Build such an adapter in a
   stage of its own, from the image that the adapter's `Dockerfile` pins, and
   copy its `/out` into the `export` stage, as `build-java` and `build-csharp`
   do. Another interpreter needs its own rule in `beside_acu`
   (`cli/src/adapter.rs`), or users set `ACU_ADAPTER_<NAME>`.
2. **The `runtime` stage.** Copy the program to `/usr/local/bin`, and the
   tools that it needs at run time from a base image pinned by tag and
   digest. Add the image to `scripts/check-pins.sh` with the file that pins
   the same version outside Docker, and list the group in
   [`CONTRIBUTING.md`](../CONTRIBUTING.md) section 4.11. When the adapter's
   own `Dockerfile` pins the same image, add a group to
   `adapters/<name>/pins` instead. Name the adapter in the image's
   `description` label. An adapter whose tools would make the image much
   larger can stay out, as the Java, C# and C++ adapters do; `install.md`
   then says so.
3. **The release archive.** Add the adapter to `scripts/release-pack.sh`: a
   program to the list `programs`, which also sets the executable mode, and
   the file that starts a folder to the list `starts`. The script refuses a
   folder that holds more or fewer adapters, so CI fails until the lists
   match the `export` stage. When a platform cannot carry the adapter, make
   the script expect that, and give the reason in `install.md`.
4. **CI.** In `.github/workflows/image.yml`, map the adapter's fixture with
   the image, and with the unpacked archives on Linux, macOS and Windows.
   Install the language's tools on those runners with its `setup-*` action.
5. **Docs.** Add the adapter's run-time needs to the table in
   [`install.md`](install.md) and in the README, and its file to the
   archive table in `install.md`.
6. **A dry run.** Run the workflow "Release" by hand from the Actions tab.
   It builds every archive and the image for both architectures, and
   publishes nothing. Download an archive from the run, and map the fixture
   with it.

An adapter that lives outside this repository needs none of these steps.
Ship a program named `acu-adapter-<name>` on the user's `PATH`, or tell
users to name it with `command:` in `atlas.yaml` or with the variable
`ACU_ADAPTER_<NAME>`. The README section ["How `acu` finds an
adapter"](../README.md#how-acu-finds-an-adapter) lists the order in which
`acu` looks.

`acu` finds an adapter in the folder that holds it (see the README, "How
`acu` finds an adapter"), so an archive needs no install step beyond
unpacking. Keep that true: put nothing that the adapter needs outside its
own file or folder.

## Which languages to cover

The goal "cover the top 66% of code" takes its meaning from one published
ranking: the PYPL PopularitY of Programming Language index. PYPL measures
how often people search for tutorials of each language, worldwide, as a
share of all such searches.

1. Source: the data file `PYPL/All.js` in the repository
   `pypl/pypl.github.io`, commit `b1d786d` of 1 November 2026 ("Nov 26").
   The row for November 2026 gives the shares below.
2. "The top 66%" means the smallest set of the highest-ranked languages
   whose shares add up to at least 66%.

| Rank | Language | Share | Running total |
| --- | --- | --- | --- |
| 1 | Python | 52.04% | 52.04% |
| 2 | Java | 12.56% | 64.60% |
| 3 | C/C++ | 8.49% | 73.09% |
| 4 | R | 4.35% | 77.44% |
| 5 | Objective-C | 3.36% | 80.80% |
| 6 | JavaScript | 2.87% | 83.67% |
| 7 | Ada | 2.07% | 85.74% |
| 8 | PHP | 1.74% | 87.48% |
| 9 | Rust | 1.74% | 89.22% |
| 10 | Swift | 1.63% | 90.85% |
| 11 | C# | 1.54% | 92.39% |
| 12 | TypeScript | 1.44% | 93.83% |

By this ranking, Python, Java and C/C++ make up the top 66%. To repeat the
count, read the last row of `graphData` in that file; JavaScript's `Date`
counts months from zero, so `new Date(2026,10,1)` names November 2026.
GitHub's Octoverse 2026 report ranks by monthly contributors instead, with
TypeScript, Python and JavaScript first; its full table sat on hosts that
the build environment could not reach, so this note does not use it.

## Decisions per language

Each adapter keeps its decisions and its limits in a file of its own,
`docs/adapters/<name>.md`, where `<name>` names the adapter's folder under
`adapters/`. The first four:

| Adapter | Languages | File |
| --- | --- | --- |
| Go | Go | [`adapters/go.md`](adapters/go.md) |
| TypeScript | TypeScript, Svelte and SvelteKit, JavaScript | [`adapters/typescript.md`](adapters/typescript.md) |
| Rust | Rust | [`adapters/rust.md`](adapters/rust.md) |
| Python | Python | [`adapters/python.md`](adapters/python.md) |

A new adapter adds its own file there and needs no change to this table.

### Other languages

The plan names Python and C# after these. Where no native adapter exists, a
tree-sitter adapter written in Rust can give symbols and names, with calls
marked `heuristic`.
