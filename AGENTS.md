# AGENTS.md

Instructions for coding agents that work in this repository. People read
[`CONTRIBUTING.md`](CONTRIBUTING.md), which holds the full rules; the section
numbers below point into it. When the two disagree, CONTRIBUTING.md wins; fix
this file in the same change.

## What this project holds

Atlas Carries Us turns a code base and its doc comments into an interactive
map.

| Path | Language | Holds |
| --- | --- | --- |
| `schema/` | JSON Schema | The data format (the contract) and the config format. |
| `adapters/go/` | Go | Reads Go code with the type checker; writes the data format. |
| `adapters/typescript/` | TypeScript | Reads TypeScript and JavaScript with the compiler API; writes the data format. |
| `adapters/rust/` | Rust | Reads Rust with rustdoc JSON and rust-analyzer's SCIP index; writes the data format. |
| `adapters/python/` | Python | Reads Python with `ast` and its own resolver; writes the data format. Standard library only. |
| `adapters/java/` | Java | Reads Java with the JDK's own compiler; writes the data format. |
| `adapters/clang/` | Python | Reads C++ with libclang; writes the data format. |
| `adapters/csharp/` | C# | Reads C# with Roslyn; writes the data format. |
| `adapters/luau/` | Rust | Reads Luau (Roblox) with `full_moon`, its own resolver and Moonwave; writes the data format. |
| `cli/` | Rust | `acu`: runs adapters, applies `atlas.yaml`, builds and serves the site, hosts the MCP server (`cli/src/mcp/`, [`docs/mcp.md`](docs/mcp.md)) and the studio's API (`cli/src/studio/`, [`docs/studio.md`](docs/studio.md)). |
| `viewer/` | TypeScript | The static viewer: one canvas and a docs panel. |
| `examples/`, `corpus/` | YAML, submodules | Configs, and public projects for tests. |
| `tests/e2e/` | JavaScript | The smoke test, the count snapshot check, the MCP client test, and the studio test. |
| `docs/` | Markdown | The spec, the config, the MCP server, adapter notes, research. |

Read `docs/schema.md` before a change that touches data. Read
`docs/research/report.md` before a change to how the map looks or behaves.

## Commands

| Task | Command |
| --- | --- |
| Every check (what CI runs) | `scripts/check.sh` |
| Every check except end to end | `scripts/check.sh --quick` |
| Pinned versions agree | `scripts/check-pins.sh` |
| One adapter's checks | `adapters/<name>/check.sh` (the TypeScript adapter's needs `npm ci` first) |
| Go adapter tests | `cd adapters/go && go test ./...` |
| Rewrite the Go golden file | `cd adapters/go && go test ./... -update`, then read the diff |
| TypeScript adapter type check, tests, build | `npm run check -w adapters/typescript && npm test -w adapters/typescript && npm run build -w adapters/typescript` |
| Rewrite the TypeScript golden file | `npm run golden -w adapters/typescript`, then read the diff |
| Viewer type check, tests, build | `npm run check -w viewer && npm test -w viewer && npm run build -w viewer` |
| Rust adapter tests | `cargo test -p acu-adapter-rust` (needs the pinned nightly; see `adapters/rust/src/toolchain.rs`) |
| Rewrite the Rust golden file | `UPDATE_GOLDEN=1 cargo test -p acu-adapter-rust`, then read the diff |
| Python adapter tests | `python3 -m unittest discover -s adapters/python/tests` |
| Rewrite the Python golden file | `UPDATE_GOLDEN=1 python3 -m unittest discover -s adapters/python/tests`, then read the diff |
| Luau adapter tests | `cargo test -p acu-adapter-luau` |
| Rewrite the Luau golden file | `UPDATE_GOLDEN=1 cargo test -p acu-adapter-luau`, then read the diff |
| Format TypeScript and friends | `npm run format` |
| acu and Rust adapter checks | `cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings && cargo test --workspace` |
| Map an example | `cargo run -- extract -c examples/chi/atlas.yaml -o out/chi.json` |
| Look at it | `cargo run -- serve -d out/chi.json`, or `cargo run -- build -d out/chi.json -o out/site` |
| Map this project | `cargo run -- extract -c atlas.yaml -o out/self.json`, then `cargo run -- serve -d out/self.json` |
| Find missing docs | `node tests/e2e/docs.mjs out/self.json` |
| Screenshots of every view | `node tests/e2e/smoke.mjs out/site out/shot` (add `--light` for the light theme) |
| Set up and edit a map in the browser | `cargo run -- studio`, or `cargo run -- serve -c atlas.yaml` for one project |
| Studio end to end | `node tests/e2e/studio.mjs ./target/release/acu out/studio` |
| MCP tools on chi and Cobra | `node tests/e2e/mcp.mjs ./target/release/acu out/mcp` (needs the chi and Cobra submodules) |
| Write acu and its adapters to a folder | `scripts/docker-export.sh` (add `--platform darwin/arm64`, `windows/amd64` or another `os/arch` for that system) |
| Pack that folder as a release archive | `scripts/release-pack.sh out/docker v0.2.0 linux/amd64 out/dist` (`.github/workflows/release.yml` runs it on a tag `v*`) |

Build the viewer (`npm run build -w viewer`) before `cargo build`; `acu`
embeds `viewer/dist` at compile time. Build the TypeScript adapter before an
`acu` run that maps TypeScript; inside this repository, `acu` runs its build.
`cargo build --release --workspace` puts `acu-adapter-rust` beside `acu`,
which runs it from there. The Rust adapter runs rustdoc and rust-analyzer
from the nightly that `NIGHTLY` in `adapters/rust/src/toolchain.rs` names.
Install it with
`rustup toolchain install nightly-2026-11-01 --profile minimal --component rust-src,rust-analyzer`.

## Run the checks in Docker

Docker is installed on each machine the developer uses, but it is not always
running. Before you run the checks locally, check it:

1. Run `docker info`. If it fails, start the docker daemon. In a cloud
   container, `service docker start` fails on `ulimit`: run
   `setsid nohup dockerd >/tmp/dockerd.log 2>&1 &`. If no daemon starts,
   tell the developer to start it. Do not run the checks outside Docker to get around it.
2. Build the pinned toolchain image once per Dockerfile change:
   `docker build --target toolchain -t acu-toolchain .` (add
   `--build-arg REGISTRY=mirror.gcr.io` on a pull limit; see "Working in a
   restricted network", item 1).
3. Run the quick checks in it: `scripts/check-docker.sh --quick`. The
   script mounts a worktree with its git folder, and passes on the proxy
   variables and the CA bundle. Do not write your own `docker run` line or
   copy the tree for this.

Use the image when the local tools differ from the pinned versions. For
example, a local Go or Rust nightly that differs from the `Dockerfile` fails
checks that pass in CI. Name the tool versions in your report when you use
the image.

## Dogfood the map server

`.mcp.json` registers this project's own map as the MCP server `atlas`:
`./target/release/acu mcp --read-only`, run in the repository root. Use it
to find your way in this code while you change it.

1. Build `acu` once, as above:
   `npm ci && npm run build -w viewer && npm run build -w adapters/typescript && cargo build --release --workspace`.
   The map of `cli/` and `adapters/rust/` needs the pinned nightly.
2. Start a new Claude Code session in the repository root. Claude Code reads
   `.mcp.json` at start only, and asks you to approve the `atlas` server.
   Approve it.
3. Call `overview` first. The first start builds the map in the background:
   about 60 s with a cold Rust build, about 20 s after. Until then,
   `overview` and `read_source` answer, and the other tools say
   `acu: the map is still building`. Later starts take the map from the
   cache in under a second.
4. Call `search` to find a symbol by name or by its first doc sentence,
   `neighbours` for its uses (each with `file:line`), `symbol` for its
   signature, docs and tests, and `read_source` for its lines. The map
   holds no string values: search text such as `acu-api` with `grep`.
5. After a change to `acu` itself, run `cargo build --release` again and
   reconnect the server (`/mcp` in Claude Code). Other changes to the code
   need no rebuild: the next start shows the old map with a note that names
   the changed files, and builds a new map in the background.
6. `--read-only` keeps the `draft_*` tools off, so no draft lands in this
   project's `atlas.yaml` by accident. To test them, add a local entry that
   takes precedence over the project one:
   `claude mcp add --scope local atlas -- ./target/release/acu mcp`.
7. Another client takes the same command. `acu agent-snippet` prints an
   entry with absolute paths for it.

## Rules

1. Run `scripts/check.sh` before you call a change done. Report failures
   with their output; never skip, delete or weaken a test to pass (4.10).
   CI skips a draft pull request, so run the checks yourself on a draft, and
   mark the pull request ready for review when CI should run (2).
2. Change the data format in four places at once: the schema, `docs/schema.md`,
   the adapter types, and `viewer/src/types.ts`. Add fields; do not remove or
   rename them without the maintainer's agreement (4.1).
3. Use the project's vocabulary: container, unit, symbol, member, item, edge,
   entry point, region, tour, adapter, plugin (4.2).
4. Build IDs from qualified names. Point every edge from the user to the thing
   used (4.3, 4.4).
5. Keep the viewer free of language words. It shows `languageKind` from the
   data. `viewer/test/words.test.ts` enforces this (4.5).
6. Sort every list an adapter or `acu` writes (4.6).
7. Start every message with the program's name; say what happened and the
   next step; write messages to standard error (4.7).
8. Open every new file with a comment that says what it holds. Give every
   item, exported or not, and every exported member a doc comment whose
   first sentence says what it does and stands alone. This project's own map
   must stay complete; `tests/e2e/docs.mjs` checks it (4.8).
9. Format with `gofmt`, `rustfmt` and Prettier; follow `.editorconfig` (4.9).
10. Change a pinned version in every file of its group;
    `scripts/check-pins.sh` lists them. Pin images by digest and npm packages
    exactly. Keep TypeScript on major version 6. `svelte` and `svelte2tsx`
    sit pinned in `adapters/typescript/package.json` and the lock file. The
    Rust nightly sits in the `Dockerfile` and `toolchain.rs`; `rustdoc-types`
    must read that nightly's JSON format, so move both together (4.11).
11. Never pair red with green, and never let colour carry meaning alone. Keep
    text at 4.5:1 and lines at 3:1 in both themes. Take colours from
    `theme.ts` and `styles.css` (4.12).
12. Write plain, simplified technical English: short sentences, one idea
    each, no metaphors. Use E-Prime in documents (4.13).
13. Mark text that you draft for regions, descriptions or tours with a
    `drafted` entry (`by`, `at`). Do not remove such a mark yourself; a person
    removes it after checking (4.13).
14. Commit public code only: invented fixtures, public corpus projects. Never
    commit generated maps, `dist/`, screenshots or private code (4.14).
15. Update a golden file or count snapshot only when the change means it to
    change. Say why in the commit message (4.10).

## Verify what you build

1. After a change to the viewer, build a site from an example, run
   `tests/e2e/smoke.mjs` with a screenshot prefix, and look at the
   screenshots for both themes.
2. After a change to an adapter, run it on the fixture and on a corpus
   project, and compare the count snapshot.
3. After a change to `atlas.yaml` handling, run `acu check` on every example.
4. For a tour or region text, check each claim against the source code.
5. For an adapter or its design record, probe two projects in one tree that
   declare the same names: a class, an overload, a second source set or
   platform, and a program or entry point. Each use points at the
   declaration that its own project sees, or makes no edge and joins a
   counted note. No two IDs match.

## Ask first

Ask the maintainer before you:

1. Raise the data format's version, or remove or rename a field.
2. Change what a colour, dash pattern or shape means on the map.
3. Add a runtime dependency, or a network call at run time.
4. Change the Ahro brand assets in `viewer/assets/`.

## Working in a restricted network

1. Docker Hub may refuse anonymous pulls ("429 Too Many Requests"). Build with
   `--build-arg REGISTRY=mirror.gcr.io`; the pinned digests stay the same.
2. A TLS-inspecting proxy needs its CA certificate in the image build: pass
   `--secret id=extra_ca,src=<ca.pem>` and the proxy variables as build
   arguments, and build with `--network host` when the proxy listens on the
   host's loopback.
3. The Go adapter needs `go` at run time, because it loads packages with
   `go list`.
4. The Rust adapter needs cargo, rustdoc and rust-analyzer from its pinned
   nightly at run time. rustdoc builds each crate's dependencies, so cargo
   fetches them from crates.io on a first run.
5. The Python adapter needs only `python3` (3.12 or later; the image pins 3.13)
   at run time. It makes no network call and installs nothing.
6. The Java adapter needs a JDK 25 or later, the C# adapter the .NET 10 SDK,
   and the C++ adapter `python3` 3.12 or later with libclang from LLVM 17 or
   later. The Luau adapter needs no tool. None of the four makes a network
   call at run time. The release archives hold all four; the container image
   holds only the Luau one.
7. The `export` stage builds the Java and the C# adapter, so Maven and NuGet
   fetch packages from Maven Central and nuget.org. Both take the CA
   certificate and the proxy variables of item 2.

<!-- qizzical:start -->
## How agents build this project

Each work package (WP) is one GitHub issue, one branch, and one PR. The
rules are in `.claude/skills/qizzical/docs/process.md`. The settings are in
`.qizzical/agentic.json`.

1. To run the build, start Claude Code in the repo on the cheapest model at low
   effort, then run `/qizzical`. It asks what to do, and offers a scrum first.
2. Before any push, run each command of the `checks` setting.
3. PRs follow `.claude/skills/qizzical/docs/pull-requests.md`. A PR that closes an issue
   leads with `Closes #N`, and uses no other closing keyword.
4. GitHub holds the state. `.claude/skills/qizzical/scripts/scrum.py snapshot` prints it.
   This file holds no status.
5. Each correction of the orchestrator becomes a rule once, with a row in
   `.qizzical/corrections.md`. Each `/qizzical scrum` reviews the orchestrator's
   own decisions (`/qizzical decisions` between meetings). The coach reads each run and opens one `QI`
   PR with small changes to the repository.
6. In a story-first epic (`.claude/skills/qizzical/docs/process.md` section 8), the tests
   are the spec. Do not change a protected path (`epic_protected`). When
   your tests pass, add your own WP ID, and no other, to the test gate
   file (`.claude/skills/qizzical/docs/testgate.md`).
7. The adversarial audit (`/qizzical audit`, `.claude/skills/qizzical/docs/adversarial-review.md`)
   runs between waves, on opus, on a frozen `main`. Auditors and verifiers
   never push, comment, or open a PR. While an audit holds the merge freeze
   (an open issue with the label `audit:freeze`), merge nothing: the merge
   gate fails. Edit `.qizzical/audit-lenses.md` to fit the project before
   the first audit.
<!-- qizzical:end -->

### Clean up when an agent ends

Each agent builds the Rust code again, and each adapter has its own image, so
a cycle can fill the disk. Other agents work on the same machine at the same
time: remove only what you made.

Every agent (implementer, reviewer, auditor, coach):

1. Put scratch copies of the repository in one folder named after the work,
   such as `<scratchpad>/wp-23/` or `<scratchpad>/review-133/`. The folder's
   name then shows its owner.
2. Give an image that you build for one test a tag with the same name, such
   as `wp-23-test`. Start containers with `docker run --rm`.
3. Before your final report, and after you push your commits, remove:
   1. your scratch folder;
   2. `target/` and `node_modules/` in your own worktree;
   3. the containers that you started and the images with your tag.
4. Keep `acu-toolchain` and the `acu-adapter-<name>` images. Later agents
   use them.
5. Never run `docker system prune`, `docker image prune` or
   `docker builder prune`. Never delete a folder that another agent made.

The orchestrator:

1. When an agent ends, check that it left nothing of the list above, and
   remove what it left. First check that its worktree holds no commit or
   change that the remote lacks. Keep the worktree itself while its pull
   request stays open.
2. Then run `df -h .`. With less than 10 GB free, start no new agent until the
   cleanup frees more.
3. At the end of the cycle, when no agent runs, run
   `docker builder prune -f --max-used-space 5GB`, and remove the
   `acu-adapter-<name>` images that no open pull request needs.
