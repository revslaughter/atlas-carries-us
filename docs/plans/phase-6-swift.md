# Plan: phase 6, the Swift adapter

This plan turns issue #28 (WP-14) into work: it records the design of the
Swift adapter before the code. WP-42 to WP-51 (#150 to #159) and WP-69 (#194)
build it. Read `AGENTS.md`, `docs/schema.md`, `docs/adapters.md` and
`docs/plans/adapter-issues.md` first.

It starts from the design comment on #28 and the code on draft PR #81. This
work package checked each claim again, with probes on real projects. "Changes
from the draft" names every change. Each number below comes from a run of
1 January 2027, on a Mac with 10 cores and 16 GB, with other work on the
machine. It ran macOS 27.3, Xcode 27.3 and Swift 6.4.4.

## Decisions

1. **The Swift compiler reads the code, in three parts of one toolchain.**
   - `swift build --enable-index-store` compiles the project and writes the
     **index store**: every use of a name, with its place, its role (a call, a
     read, a definition) and the declaration around it.
   - `swift-symbolgraph-extract` reads each compiled module and writes a
     **symbol graph**: declarations, doc comments, signatures, access levels.
   - `libIndexStore`, a C library of the toolchain, reads the index store.

   The adapter joins the two outputs by USR, the compiler's own name for a
   symbol. Version **6.4.4**, licence Apache 2.0 with the Runtime Library
   Exception. The options that this record rejects:

   | Rejected | Reason |
   | --- | --- |
   | SwiftSyntax alone | It resolves no names. Every call would count as `heuristic`. It adds a package dependency. |
   | SourceKit-LSP | It needs the same build, and answers one query at a time. |
   | IndexStoreDB | It adds a package dependency and a database. The C library gives the same facts. |
   | Symbol graph flags in the build (`-emit-symbol-graph`), as in the draft | They crash the compiler. See "The compiler crash". |
   | `swift package dump-symbol-graph` | It builds with the same flags. It failed on a Vapor app. |

2. **A Swift program without package dependencies.** Foundation parses JSON
   and runs processes. A small C target declares the few functions of
   `libIndexStore` that the adapter needs, and loads the library from the chosen
   toolchain with `dlopen`. Xcode ships the library without its header.
3. **The toolchain pin: 6.4.4**, in the image `swift:6.4.4-bookworm`, digest
   `sha256:37ae0d69ba39e61cd452d1ec0f0767bbf79885a3a2049c7bb9cd81ada3831b5a`.
   Swift names no LTS release. 6.4.4 came out on 16 December 2026, so it passes
   the two weeks of CONTRIBUTING 4.11, and Xcode 27.3 holds the same version.
   The draft's pin, 6.4.1, lags behind it. `adapters/swift/.swift-version` holds
   the number, and `adapters/swift/pins` compares the two.
4. **The adapter compiles the mapped project.** It has no mode that reads
   source text alone. "What a build can run" says what follows from that.
5. **The doc format: `markdown`.** The schema lists it. This work changes no
   contract.

## The trial run

The corpus project stays `apple/swift-argument-parser` 1.8.2, commit
`6a52f3251125d74daf04fcbd5e6f08a75d074382` (4 June 2026, Apache 2.0). It needs
no other package, and holds a library, commands, XCTest tests and extensions of
outside types. It holds no macro and no Swift Testing test; the fixtures cover
those. No newer release exists.

The draft adapter of PR #81 gave the first numbers:

```sh
acu-adapter-swift --root swift-argument-parser \
  --plugin argument-parser --plugin swift-main --out out.json
```

| Run of the draft | Time | Peak memory |
| --- | --- | --- |
| macOS, first run | 18.6 s | 1,556 MB (largest process) |
| macOS, second run | 3.1 s | |
| Linux container, 4 CPUs, 8 GB | 29.5 s | 1,131 MiB |
| Linux container, 4 CPUs, 4 GB | 23.2 s | 1,239 MiB |
| Linux container, 2 CPUs, 2 GB | 45.9 s | 1,181 MiB |
| Linux container, second run | 4.6 s | 353 MiB |

The four Linux runs gave the same 125 containers, 1,743 symbols and 2,088
edges. macOS gave 133, 1,774 and 2,110, because `#if` picks other code there.

The Linux runs used the image `swift:6.4.4` (Ubuntu 26.04, arm64). Then the steps
of this record ran by hand, in the same image:

```sh
swift build --package-path P --scratch-path S --enable-index-store -v
swift-symbolgraph-extract -module-name M … -output-dir D   # once per module
swift build --package-path P --scratch-path S --enable-index-store --build-tests
```

| Step | 4 CPUs, 4 GB | 2 CPUs, 2 GB |
| --- | --- | --- |
| Build the targets of the map | 19 s | 49 s |
| Build the tests | 20 s | 48 s |
| Both, peak memory | 1,368 MiB | 1,255 MiB |

The extraction took 0.1 to 1.2 s for each of the 10 modules, with a peak of
138 MiB. It gave the same symbols as the draft's flags: 1,343 on Linux and
1,366 on macOS.

**The limits for swift-argument-parser: 300 seconds and 2 GiB**, on Linux with
2 CPUs. `adapters/swift/check.sh` runs the map under `timeout 300` in a
container with `--memory 2g --memory-swap 2g`. The build takes 245 MB of disk.

On macOS, the first extraction also compiles the modules of the SDK: 20 to
62 s, once. It reuses the module cache of the build after that, and takes half
a second.

### Other real code

These public projects join no submodule. The author of the step clones each one
to a scratch folder, and reports the result in the pull request.

| Project | Proves | Step |
| --- | --- | --- |
| `apple/swift-nio`, module `NIOCore` | IDs; the compiler crash | symbols |
| `vapor/vapor` 4.122.4, `cf69b53` | IDs; extraction with many module maps | symbols |
| An app on Vapor 4.122.4, written for the test | `vapor` against the real library | `vapor` |

Vapor's `main` branch asks for macOS 27, so the probes used the release.

## The compiler crash (#194, item 2)

The draft passed four flags to every module, dependencies and tests included.
A Vapor app reproduces the crash of #194: `swift-frontend` stops in
`SerializeSILPass` while it writes the symbol graph of `NIOCore`. Probes on
`NIOCore` alone narrowed it down:

| Flags | Result |
| --- | --- |
| none | builds |
| `-emit-symbol-graph` | builds |
| the same with `-emit-extension-block-symbols` | builds |
| the same with `-symbol-graph-minimum-access-level internal` | builds |
| the same with `-symbol-graph-minimum-access-level private` | crashes |

`swift-symbolgraph-extract` reads the compiled `NIOCore` at the level
`private` without a crash. So:

1. **No build of the adapter carries a symbol graph flag.** The test build
   needs the index store only. This answers the question of the scrum: a
   build without the flags works where the build with them crashes. The private
   project of #194 stays untested.
2. The extraction runs once for each module of the map. When it fails for one,
   it runs again at the level `internal`, and a note names the module. When that
   fails too, the run stops.
3. **Tests build after the map.** First `swift build` builds the targets of the
   map. A failure there stops the run. Then `swift build --build-tests` runs.
   One broken test target fails that whole command, so the adapter then builds
   each test target alone (`--target <name>`). It keeps those that build, and a
   note names each other one, with the first error line, and says that its tests
   are missing. A probe with one broken test target confirmed this. The adapter
   ignores the index records of a target that failed.

## What the adapter reads

1. **The package.** `swift package describe --type json` names the package, its
   targets and their files. The map holds each Swift target of the root package:
   libraries, executables and macros. Test targets give tests only.
   Dependencies, plugin targets and snippets stay out.
2. **The build folder.** `<root>/.build/acu`, or the option `scratchPath`. The
   adapter writes a `.gitignore` with `*` into it, so git shows nothing, also in
   a project that does not ignore `.build`. The project's own build stays
   untouched, and a later run starts from this one.
3. **No change to the project.** SwiftPM writes a `Package.resolved` into the
   project when none exists. Each call passes
   `--only-use-versions-from-resolved-file`, which refuses that. A package
   without dependencies needs no such file. Another one without it stops with
   the next step: run `swift package resolve`.
4. **The compiler arguments.** The extraction needs the search paths of each
   module: `-I`, `-F`, `-Xcc`, `-sdk`, `-target`, `-module-cache-path`, and the
   folder of `-emit-module-path`. A guess from the folders failed on a Vapor app
   (`missing required module 'CVaporBcrypt'`). `swift build -v` prints the full
   `swiftc` command of each module, and the same words from there worked on
   Linux, on macOS and in Xcode. The build prints the command only when it
   compiles, so the adapter stores the arguments in the scratch folder. When one
   module lacks them, the adapter deletes that module's build folder and builds
   again.
5. **The index store.** The units of the map's modules and of the built test
   targets. A file may have several units (two platforms, two targets). The
   adapter takes the **union** of their occurrences, and drops a second one with
   the same file, line, column, USR and roles. It skips units of files that no
   longer exist, and resolves symbolic links in every path, because one build
   can name both `/tmp` and `/private/tmp`.
6. `include` and `exclude` match each source file, relative to the root.
7. **Code inside `#if`** reads as the build sees it: the `Debug` configuration,
   on the host. A branch for another platform stays off the map.
8. **Places and docs.** The extraction gives no location for a symbol below
   `public` in some cases: 108 of 1,366 symbols. The definition in the index
   store gives it. It drops the doc comment of 12 private ones. The adapter
   reads those from the source above the declaration.
9. **Options.** `swift` names another `swift` program. `indexStoreLibrary` names
   another library. `skipBuild: true` reads the output of an earlier run.
   `xcode` and `swiftBuild` belong to the next section.

## An Xcode app beside a package (#194, item 1)

The maintainer approved Xcode and `xcodebuild` on 1 January 2027, on macOS
only, when the config asks for it. The probes used an invented package with a
library, and beside it an `.xcodeproj` with an iOS app that imports the library
and uses `AVAudioSession`.

### The option

```yaml
languages:
  - adapter: swift
    root: .
    options:
      xcode:
        project: App/LendApp.xcodeproj
        scheme: LendApp
        configuration: Debug # the default
        destination: generic/platform=iOS Simulator # the default
        allow: ["LendApp: Run SwiftLint"] # build steps that may run
```

1. Without `xcode`, the adapter never starts `xcodebuild`.
2. `project` and `scheme` have no default. `xcodebuild -list -json` gives the
   schemes, so the message for a missing or wrong one lists them.
3. One entry names one project and one scheme. A scheme may build several
   targets, and each Swift target that it builds joins the map.
4. `swiftBuild: false` beside `xcode` skips `swift build`, for a package that
   only builds for iOS. The package's modules then come from the Xcode build,
   and a note says that the package's tests are missing.
5. An `.xcworkspace`, and an Xcode project without a `Package.swift` at the
   root, stay out. Each stops with a message that says so.

### The route

```sh
xcodebuild build -project P -scheme S -configuration Debug \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath <scratch>/xcode \
  -disableAutomaticPackageResolution -skipPackageUpdates \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO \
  COMPILER_INDEX_STORE_ENABLE=YES ONLY_ACTIVE_ARCH=YES ARCHS=arm64
```

1. The build succeeded in 9 to 15 s, without a signing identity or a device.
   An Intel Mac takes `ARCHS=x86_64`.
2. It writes one index store, `Index.noindex/DataStore`, which covers the app
   and the package. There, `ShelfModel.lend()` of the app calls
   `Library.borrow(_:)` of the package. That gives the edge of #194.
3. Its log holds the compile command of each module in the form that
   "What the adapter reads" item 4 describes. The extraction from it worked for
   the app, with the simulator SDK, and for the package.
4. Everything that `xcodebuild` prints goes to a log file in the scratch
   folder. The last error lines go to standard error.

### How two index stores join

1. A package symbol has the same USR in a macOS and an iOS build. So the adapter
   reads both stores into one table, keyed by USR, and takes the union of the
   occurrences by the rule above.
2. The union matters. In the probe, a method inside `#if os(iOS)` appeared in
   the Xcode build alone, and one inside `#if os(macOS)` in `swift build` alone.
   The newest unit of each file, as the draft reads it, would lose one of them.
3. Each package symbol appears once. Its facts come from the symbol graph of
   `swift build`; the graph of the Xcode build adds the symbols that the first
   one lacks.
4. A declaration that `#if` writes twice, once for each platform, has one USR
   and two places. The place from `swift build` counts, and a note counts them.

### When it cannot run

Each of these stops the run with a message that starts with the program's name
and gives the next step: a system other than macOS, no `xcodebuild`, only the
command line tools selected (`xcode-select`), no iOS platform in Xcode, and a
failed build.

## What a build can run

A compile of a Swift project runs code of that project. The probes planted a
program in each place, and let it write outside the project. The first three
rows come from `swift build`. In Xcode, a probe ran the plugin of the local
package: Xcode asked nothing and used the same sandbox.

| Code | Runs in | macOS | Linux |
| --- | --- | --- | --- |
| The manifest, `Package.swift`, of the package and of each dependency | `swift package`, `swift build`, `xcodebuild` | ran; the write failed | ran; **wrote** |
| A [build tool plugin][se0303] | `swift build`, `xcodebuild` | ran; the write failed | ran; **wrote** |
| A [macro][se0382] | `swift build`, `xcodebuild` | ran; the write failed | ran; **wrote** |
| A command plugin | only when a person calls it | does not run | does not run |
| A [script phase][xcode-phases] of an Xcode target | `xcodebuild` | ran; **wrote** | |
| A scheme's pre-action | `xcodebuild` | ran; **wrote** | |
| A compiler named by a setting (`SWIFT_EXEC`) | `xcodebuild` | ran; **wrote** | |

On macOS, SwiftPM starts the first three in a sandbox. On Linux, it has none.
`ENABLE_USER_SCRIPT_SANDBOXING=YES` does not help: a script phase still wrote to
the home folder and reached the network. Build rules and external build targets
name their own commands too, so this record treats them as script phases.

### The guard

1. **Trust comes first.** The adapter stays out of `RESTRICTED_ADAPTERS`, as the
   Rust adapter does. The studio then asks for trust before it runs, and
   restricted mode skips the project. On the command line, the person who runs
   `acu extract` gives that trust. `docs/adapters/swift.md` says so first.
2. **The adapter weakens no protection.** It never passes `--disable-sandbox`,
   `-skipPackagePluginValidation` or `-skipMacroValidation`. When Xcode refuses
   a plugin or macro that nobody has approved, the run stops with Xcode's
   message, and the next step: open the project in Xcode and check the plugin.
3. **It says what will run.** Before the first build, a line on standard error
   names the root package's build tool plugins and macros, and each dependency
   in `Package.resolved`, because a dependency can bring its own.
4. **Xcode's own steps need a name in the config.** Before `xcodebuild build`,
   the adapter lists, for the project and each project that it references:
   script phases, build rules and external build targets (from `project.pbxproj`,
   through `plutil -convert json`), and the pre-actions and post-actions of the
   scheme. Each has a name, `<target>: <step>`. When `allow` lacks one, the run
   stops before the build, prints each missing name with the first line of its
   script, and says to read it and add it to `allow`.
5. `xcodebuild -showBuildSettings -json` gives the settings that replace a tool:
   `SWIFT_EXEC`, `SWIFT_DRIVER_SWIFT_EXEC`, `CC`, `CPLUSPLUS`, `LD`, `LDPLUSPLUS`
   and `LIBTOOL`. An ordinary project sets none of them. A value there needs the
   name `<target>: SWIFT_EXEC` in `allow`. A probe showed that this command runs
   no script phase.
6. A project file or scheme that the adapter cannot read in full stops the run.
7. `allow` names steps, not their text, so a changed script with an old name
   runs. The limits say so.

**How the adapter avoids running the code itself.** It runs no product of the
build, no test and no command plugin. It starts only the tools of the chosen
toolchain, by full path. It reads the mapped project's outputs (symbol graphs,
index records, logs) as data, and loads no library from the scratch folder or
the root. `swift test list` would start the test program, so the adapter never
calls it.

**The network.** `swift build` fetches the dependencies that
`Package.resolved` names, on the first run, as cargo does for the Rust adapter.
The adapter itself opens no connection.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The package | `swift:pkg:<name>` | `package`, "package" |
| An Xcode project | `swift:xcode:<name>` | `package`, "Xcode project" |
| A target | `swift:mod:<Module>` | `module`, "library module", "executable module", "macro module" or "app module" |
| A folder with source files: the unit | `swift:dir:<Module>/<folder>`, or `swift:dir:<Module>` | `directory`, "folder" |
| A file | `swift:file:<path>` | `file`, "file" |

1. The unit counts as the folder: swift-argument-parser holds 52 files in one
   module, in seven folders by job. Units stay flat under their module.
2. `<Module>` means the compiler's module name (`PRODUCT_MODULE_NAME` in Xcode).
   When an app and a package target share one, the app's gains `@<project>`.
3. A file that two targets compile belongs to the first one, by name, and a note
   counts it.

### Symbol IDs

`swift:<Module>#<path>`. The path follows [DocC's symbol links][docc-links]:
the enclosing types and the name, joined with dots, with argument labels.

| Case | ID |
| --- | --- |
| A member | `swift:Lending#Library.borrow(_:)` |
| Overloads that differ in labels: `find(id:)`, `find(title:)` | `…#Library.find(id:)`, `…#Library.find(title:)` |
| A nested type; its member | `…#Library.Shelf`; `…#Library.Shelf.count` |
| An initializer, a subscript, an operator | `…#Book.init(title:)`, `…#Shelf.subscript(_:)`, `…#Book.==(_:_:)` |
| A member of an extension of `Library`, in any file of its module | `…#Library.close()` |
| An extension of an outside type, all its blocks together | `swift:Lending#Swift/String` |
| Its member | `swift:Lending#Swift/String.shout()` |
| An extension, in `App`, of a type of the map's module `Lending` | `swift:App#Lending/Library.badge` |
| A requirement and its default implementation | `…#Store.save()`, `…#Store.save()[extension]` |
| A default implementation with conditions | `…#Store.save()[extension where Self:Sendable]` |
| Overloads that differ in types only | `…#find(_:)-(String)->Book?`, `…#find(_:)-(Int)->Book?` |
| The same, one of them `async` | `…#load()-()->Book`, `…#load()-()async->Book` |
| Generic overloads that differ in their conditions only | `…#encode(_:)-(C)[where C:Content]` |
| Private symbols of two files with one path | `…#helper()@<file>:<line>` |
| Top-level code of `main.swift` | `swift:App#main.swift` |

The plain path comes first. These steps apply to a **clash** only, in this
order, and each step touches only the symbols that still clash:

1. A member of an extension that extends a protocol, or that has conditions,
   gains `[extension]` or `[extension where …]`, with the conditions sorted. A
   requirement so keeps the plain path.
2. Every symbol left gains its parameter and result types, `-(A,B)->C`, in
   DocC's form, without spaces. `async` stands before `->`.
3. Every symbol left that has generic conditions gains `[where …]`.
4. Every symbol left gains `@<file>:<line>`.

A probe ran the steps on all symbols down to `private`. The columns give the
symbols that still share an ID:

| Module | Symbols | Plain path | Step 1 | Step 2 | Step 3 |
| --- | --- | --- | --- | --- | --- |
| `ArgumentParser` | 1,115 | 93 | 47 | 8 | 6 |
| `NIOCore` | 2,277 | 307 | 174 | 30 | 10 |
| `Vapor` | 3,185 | 344 | 246 | 8 | 6 |

So step 4 covers at most 10 symbols of a module. The draft gave `@<file>:<line>`
to all of them, and an edit above a declaration then broke its ID.

## Symbols

| Swift | `kind` | `languageKind` |
| --- | --- | --- |
| `struct`; `class`; `actor` | `struct`; `class`; `class` | the same words |
| `enum`; a `case` | `enum`; `constant` | "enum"; "case" |
| `protocol` | `interface` | "protocol" |
| An extension of a type outside the module | `namespace` | "extension" |
| `func` at the top level; in a type | `function`; `method` | "function"; "method" |
| An operator function | `function` or `method` | "operator" |
| `init`; `deinit` | `constructor`; `method` | "initializer"; "deinitializer" |
| An `init` that the compiler adds, such as `Book(title:)` of a struct | `constructor` | "implicit initializer" |
| `subscript` | `method` | "subscript" |
| `var`, `let` in a type | `property` | "property" |
| `var`; `let` at the top level | `variable`; `constant` | the same as `kind` |
| `typealias`; `associatedtype` | `type_alias` | "typealias"; "associated type" |
| `macro` | `macro` | "macro" |
| The statements of `main.swift` | `function` | "top-level code" |

1. A member's `parent` names its type, also when an extension in another file
   declares it. In the draft, a default implementation sat under its file.
2. All blocks that extend one outside type in one module make one symbol, at the
   first block by path and line. A note counts the types with several blocks.
3. `main.swift` makes a symbol when it holds a statement. Without it, the calls
   of a script have no owner: the draft dropped them in silence. The C# adapter
   treats top-level statements the same way.
4. `exported` holds for `public` and `open`, with every type around it exported.
5. `modifiers` hold the access level and the words as written, sorted.
   `annotations` hold the attributes as written, attached macros included.
6. `signature` comes from the declaration fragments: each parameter's label,
   name, type with `refs`, `optional`, `default`, and `rest` for `T...`. The
   result type, `async`, `throws` and the thrown type follow.
7. `satisfies` lists the outside superclass and protocols that the code names.
   Inferred ones, such as `Sendable`, stay out.
8. **Implicit initializers** make symbols, at the line of their type, as in the
   Kotlin plan. The symbol graph lists them without a place, and
   the index store holds no written definition. In the draft, `Book(title: "x")`
   of a plain struct gave no edge.
9. Local functions and types, closures, accessors, and other members that the
   compiler or a macro writes make no symbol.
10. An unreadable file adds a note. A file with a syntax error stops the build,
    and so the run.

## Docs

[Writing symbol documentation][docc-docs], [asides][docc-asides] and
[symbol links][docc-links] give the rules.

1. `///` and `/** */` both hold Markdown: paragraphs, lists, code, headings,
   quotes, tables. The first paragraph gives the summary.
2. The fields, with any case, and with `-`, `*` or `+`:

   | Field | Goes to |
   | --- | --- |
   | `- Parameter x:`, and the list below `- Parameters:` | `params`, or `typeParams` for a generic parameter |
   | `- Returns:` | `returns` |
   | `- Throws:` | `throws` |
   | `- Note:`, `Important`, `Warning`, `Tip`, `Experiment`, also as `> Note:` | `tags` |
   | Any other `- Word:` of the old Swift markup, such as `- Complexity:`, `- SeeAlso:` | `tags`, text kept |

3. A link in double backticks resolves from the symbol outwards: its type, the
   enclosing types, the module, then the other modules of the map. The
   suffixes of DocC (`-method`, `-(Int)->Bool`, a hash) help to pick one. A
   target on the map becomes a `sym:` link. Any other, also one that fits
   several symbols, becomes code. `<doc:…>` keeps its text.
4. `@available(*, deprecated, message: "…")` fills `deprecated`. So do the forms
   `renamed:` and `deprecated: 2.0`.
5. Without a doc of its own, a member takes the doc that the extraction reports
   from a requirement or a superclass on the map. A doc from outside, such as
   the 855 of Apple's frameworks in the small app of the probe, stays out.
6. `raw` keeps the comment as written.
7. A module takes the root article of its `.docc` folder. A file takes the
   first `//` comment above its first declaration, unless it holds a licence,
   in the format `plain`.
8. Members, cases, initializers, subscripts, associated types and macros take
   docs by the same rules. A link in a doc makes no edge.

## Edges

Every edge points from the user to the thing used. **Every edge counts as
`exact`**: the compiler bound each name, or the build would have failed. No rule
of this record guesses, so no edge counts as `heuristic`. What the compiler does
not say goes to a counted note.

### Calls and property code

`from` names the function, initializer, property, subscript or top-level code
around the use. An accessor, an observer (`didSet`) and an initial value count
for their property. A closure, a local function and a local type count for the
declaration around them. Probes confirmed each row in the index store, and most
of the other forms. The named facts of WP-45 cover them all.

| Construct | Edge | Other common forms |
| --- | --- | --- |
| A function or method call | `calls` | `a.f()`, `a?.f()`, `Self.f()`, static and class methods, generic calls, `super.f()`, a trailing closure, `try await f()`, a call inside string interpolation, a default argument, a call on implicit `self` |
| A call through a protocol | `calls`, to the requirement | `any P`, `some P`, `<T: P>`, a `where` clause |
| An initializer | `calls`, to the `init`, written or implicit | `T(…)`, `T.init(…)`, `.init(…)`, through a `typealias`, `self.init`, `super.init`, `Self(…)` |
| A function used as a value | `calls` | `use: show`, `self.create`, `Type.method`, `map(f)`, `#selector(f)` |
| An operator | `calls`, to the operator function | infix, prefix, postfix, `a += b`, `==` that the code writes |
| A subscript | `calls`, to the subscript | read, write, `a[i] += b`, a static subscript, `@dynamicMemberLookup` |
| `callAsFunction` | `calls` | `value(…)` |
| A `for` loop | `calls`, to `makeIterator` and `next` that the map holds | `for await` |
| A result builder | `calls`, to its `build…` functions that the map holds | on a function, a property, a closure |
| A read or write of a property that runs code | `calls`, to the property | a computed property, `didSet`, `lazy`, a property wrapper of the map, a requirement, a key path `\.area` |
| A `case` with a payload | `calls`, to the case | `Kind.a(b)`, `.a(b)` |
| Top-level code | `calls`, from the top-level code | a statement, a global's initial value in `main.swift` |

1. The index store marks some of these as `implicit`: iterators, builders,
   wrappers, accessors. The draft dropped every implicit occurrence, and so lost
   these edges. The adapter keeps an implicit occurrence when its target has a
   declaration in the map's source, unless it belongs to a macro.
2. **Macros.** An implicit occurrence at the place of a macro's `#` or `@`
   belongs to the expansion. The adapter skips it, and a note counts the uses.
   Arguments in the source stay: in `#str(shown())`, `shown()` gives an edge.
3. A property runs code when the index store holds an accessor for it that the
   source writes, when it says `lazy`, when it has a wrapper of the map, or when
   a protocol requires it. A read of a stored property makes no edge.
4. Statements of `main.swift` have no caller in the index store. Their file
   gives it.

### Types and modules

| Construct | Edge | Other common forms |
| --- | --- | --- |
| A superclass | `extends` | through a `typealias` |
| A protocol that refines another | `extends` | `protocol A: B`, `where Self: B` |
| A conformance | `implements` | on the type, in an extension, in another module, with conditions, `P & Q`; an actor, an enum |
| An `override` | `overrides`, to the superclass member | a property, a subscript, an `init` |
| A default implementation | `overrides`, to the requirement | with conditions |
| A property's type | `field_type` | an inferred type, a case's payload, a global |
| A parameter's type | `param_type` | `inout`, `T...`, a closure's parameter, a generic constraint |
| A result's type | `return_type` | `some P`, a thrown type `throws(E)`, a subscript's result |
| A folder whose code names a symbol of another | `imports`, folder to folder | another module's folder, the app to the package |

1. Each type edge covers optionals, arrays, tuples, function types and generic
   arguments. A `typealias` counts itself, not its target.
2. The edge from a default implementation continues a trace from a requirement
   to the code that runs. The Kotlin plan uses `overrides` the same way.
3. Outside modules go to `externalImports`. `Swift` and modules that start with
   `_` stay out.

### Constructs without an edge

A counted note covers each of these:

1. code that a macro writes;
2. a message by name: a use of `NSSelectorFromString`, or of `perform(_:)` and
   its kin with a name from it;
3. a use of a C or Objective-C symbol of the same package;
4. an occurrence inside the map that no declaration of the map owns.

No edge and no note: `T.self`, `is T`, `as? T`, the type of a local variable, an
attribute, and a `case` without a payload or in a pattern. The index store writes
nothing for a call of a closure in a parameter or local variable (`handler()`),
so no note can count it. The limits name it.

## Tests

| Framework | A test | Documentation |
| --- | --- | --- |
| XCTest | a method `test…` without parameters and result, also `async` or `throws`, in a subclass of `XCTestCase` | [Defining test cases and test methods][xctest] |
| Swift Testing | a function with `@Test`, at the top level, in a type, or in an extension | [Defining test functions][testing-define], [suites][testing-suites], [parameters][testing-params] |

1. The index store gives both: the superclass by its USR, and `@Test` as a use
   of the macro from the module `Testing`. So a struct with a method
   `testLooksLike`, or another macro named `Test`, adds no test.
2. A `private` or `fileprivate` XCTest method adds no test: `swift test list`
   left the private one of the probe out, and the draft listed it.
3. **Names** match `swift test list`: `CoreTests.SubCase/testBorrow`,
   `CoreTests.Suite/Nested/returns()`, `CoreTests.free()` for a top-level one. A
   test in an extension carries its type: the draft wrote `CoreTests/inExt()`
   for `CoreTests.Su/inExt()`.
4. A subclass runs the tests that it inherits. Each class then has its own test,
   as the tool lists them.
5. **Which symbols a test records.** Every symbol of the map that its body
   names. When the body uses a helper of a test target, or a member of the
   test's own class, the symbols that this one names count too, at any depth.
   The draft read the body alone: `testViaHelper` recorded nothing.
6. `setUp`, `tearDown`, and the `init` of a suite do not count. A disabled test
   counts. A parameterised test counts once.
7. Code inside `#expect(…)` counts, because the source writes it.
8. Tests of an Xcode project (`xcodebuild test`) stay out.

## Entry-point plugins

`adapters/swift/acu-adapter.json` lists `swift-main`, `argument-parser` and
`vapor`. Each has its own file in `Sources/AcuSwift/Plugins/`. A call counts by
its USR, so a function with the same name elsewhere never counts.

A **constant** means: a string literal without interpolation, a `let` with such
a value (top-level, static or local), or a concatenation of constants.

### `swift-main`

[SE-0281][se0281] and the language's [attributes][attributes] give the rules.

1. A type with `@main` and a `main()` that the map holds: `static` or `class`,
   also `async` or `throws`, in the type, an extension, a superclass or a
   protocol extension. The handler: that function.
2. A `main.swift` with statements. The handler: its top-level code.
3. The entry: kind `cli`, named after the executable target.
4. A `@main` type whose `main()` comes from a library (a SwiftUI `App`, an
   ArgumentParser command), and `@UIApplicationMain`, make no entry: the schema
   asks for a function of the map as the handler, and has no kind for an app. A
   note names each one.

SwiftUI's `App` and `Scene` types, which the report asked for, so get a note and
no plugin. They stay on the map as types.

### `argument-parser`

[Defining commands and subcommands][ap-commands] gives the rules.

1. A command: a type that conforms to `ParsableCommand` or
   `AsyncParsableCommand`. A root: one that no other command of the map lists.
2. The name: `commandName:` in `configuration` when constant, else the type's
   name in kebab case by the library's own rule (`URLSession` gives
   `url-session`).
3. `subcommands:` and each `CommandGroup(name:subcommands:)` in
   `groupedSubcommands:` add a level. A group's name shows in the help only, so
   it joins no path. `configuration` may hold a stored or a computed value.
4. The entry: kind `cli`, the full path, such as `math stats average`. The
   handler: `run()` of the type, an extension, or a protocol extension of the
   map. A command without one makes no entry.
5. A command with `defaultSubcommand:` gives one more entry for its own path,
   with the default's `run()` as the handler: `math` runs `Add.run()`. The
   library's `CommandParser` picks the default before the command's own `run()`.
6. A command that two parents list gives one entry for each.
7. A note counts: aliases, a name that is no constant, and a list that is no
   array literal of `X.self`. The commands below such a list count as roots.

### `vapor`

[Routing][vapor-routing], [controllers][vapor-controllers] and
[WebSockets][vapor-websockets] give the rules, and the source of Vapor 4.122.4
the full list of functions. The draft's plugin ran on an app of 47 lines that
uses each form against the real library. It wrote 30 entries. Nine had a wrong
path or method, and five routes were missing, all without a note:

| Source | Draft | This record |
| --- | --- | --- |
| `app.get("b", .parameter("x"), .catchall)` | `GET /b` | `GET /b/:x/**` |
| `app.get("c", .anything, "d")` | `GET /c/d` | `GET /c/*/d` |
| `app.get(["e", "f"])` | `GET /` | `GET /e/f` |
| `app.get(PathComponent(stringLiteral: root))` | `GET /` | `GET /const` |
| `app.get(K.v)`, a static constant | `GET /` | `GET /kv` |
| `app.on(.RAW(value: "PURGE"), "p")` | `RAW /p` | `PURGE /p` |
| `g.group("g2") { $0.get("i") … }` | `GET /i` | `GET /g1/g2/i` |
| `sub(app.grouped("sub"))`, routes in `sub` | `GET /inner` | `GET /sub/inner` |
| `for n in ["l1", "l2"] { app.get(.constant(n)) }` | `GET /` | a note |
| `app.webSocket("ws")` | nothing | `GET /ws` |
| `c.boot(routes: app.grouped("direct"))`, three routes | nothing | `/direct/todos` … |
| `app.add(Route(…))` | nothing | a note |

1. `get`, `post`, `put`, `patch`, `delete` and `on(_:)` make an entry.
   `webSocket` makes a `GET` entry. The method of `on` folds from `.GET`, and
   from `.RAW(value:)` with a constant.
2. Path parts: `"a"`, `":id"`, `"*"`, `"**"`, `.constant`, `.parameter`,
   `.anything`, `.catchall`, an array of these, `PathComponent(stringLiteral:)`,
   and a constant. A slash inside a part stays: `"s/l"` gives `/s/l`.
3. `grouped` and `group` with a path add a prefix, in chains, through a `let`,
   and through the closure's parameter or `$0`. With middleware, they add none.
4. `register(collection:)` carries the prefix into the controller's
   `boot(routes:)`. So does a direct call of it, and a call of any function of
   the map that takes a `RoutesBuilder` or `Application`, once for each call,
   across files.
5. A function that takes a `RoutesBuilder` and that nothing calls starts at `/`,
   and a note counts it. The option `prefixes` gives its prefix.
6. The handler: with `use:`, that function; with a closure, the function around
   it, with `inline: true`. For a function outside the map, `externalHandler`.
7. A note counts: a part, a prefix or a method that is no constant, with the
   routes below it; a route in a loop; `add(Route(…))`. None makes an entry.

## Answers to the open questions

1. **Apple-only frameworks.** A package that imports UIKit or SwiftUI fails to
   build on Linux, and so in a container. The adapter then stops, names the
   module that the compiler misses, and says to run on macOS. An iOS app needs
   Xcode and the option `xcode`, on macOS. A package for Linux and macOS works on
   both.
2. **Macro expansions.** The adapter skips them with a counted note, and keeps
   the macro's name in `annotations`, its arguments, and a `macro` declaration.
   An expansion has no line in the repository that a reader could open.
3. **The toolchain.** Swift 6.4.4. `swift-tools-version` sets the oldest SwiftPM
   that may read the manifest, and a newer one reads old manifests in their old
   language mode. SwiftPM refuses a newer number, and the adapter passes that
   message on with the version that it ran. The adapter itself needs Swift 6.4
   or later, because it reads the log and the folders of that build system. The
   option `swift` names another toolchain.

## Notes

The output's notes name, when they apply, each with a count: macro uses; each
entry of "Constructs without an edge"; outside types with several extension
blocks; files of several targets; declarations that `#if` writes twice; modules
that the extraction read at `internal` only; test targets that did not build;
unreadable files; files in C or Objective-C; and the tests and entry points that
a rule above counts.

## Fixtures

Each step owns `adapters/swift/testdata/<step>/` and
`adapters/swift/testdata/golden/<step>.json`. The steps: `skeleton`, `symbols`,
`docs`, `types`, `calls`, `testfail`, `xcode`, `tests`, `swift-main`,
`argument-parser`, `vapor`.

1. Each folder holds its own small package of the invented lending library, and a
   `request.json` with the options and plugins. The harness finds a new folder
   without a change to shared code.
2. Stand-ins of Vapor and ArgumentParser sit in `<step>/third_party/`, as local
   packages with the real module names, so the tests need no network and the
   USRs match. The stand-in of Vapor holds every function of the rules above.
3. The golden file of `xcode` needs macOS. Its test says so and skips elsewhere;
   the macOS job runs it.
4. `examples/lending-swift/atlas.yaml` has one entry for each fixture package,
   without `testfail` and `xcode`, and the three plugins. It holds a count
   snapshot. Each fixture names its package and modules after its step, so no ID
   repeats.

## Limits

1. The project must build. Without a build, the adapter writes no map.
2. The map shows one configuration on one platform, or two with `xcode`.
3. Code that macros and plugins generate stays off the map.
4. C, C++ and Objective-C targets stay off the map. The C++ adapter reads C++.
5. A call through a protocol ends at the requirement. The viewer continues to
   the types that conform.
6. A new overload changes the ID of the one that had the plain path. Links and
   `atlas.yaml` entries that name it break.
7. `allow` names an Xcode step, not its content.
8. `-Xswiftc` flags and package traits that a project needs have no option yet.
9. Workspaces, Xcode projects without a package, and Xcode tests stay out.
10. Closure values, reflection, `@objc` messages by name and dependency
    containers hide what code runs.
11. On Linux, nothing stops a manifest, plugin or macro from writing outside the
    project. Map code that you do not trust in a container.

## Risks

1. **The log and the folder layout** of the build system have no promise of
   stability. The adapter keeps both in `Build.swift`, and the corpus run catches
   a change.
2. **The compiler** may crash on other code. The extraction touches one module
   at a time, and no flag changes the project's own build.
3. **Xcode moves every year.** The macOS job pins the Xcode version. GitHub often
   has no macOS runner free (`image.yml` says so), so this job may wait.
4. **A bridging header** in an app did not appear in the probes. WP-69 tests it.
5. **Disk.** A Vapor app needs 1.8 GB in the scratch folder. The adapter checks
   nothing; the message of a full disk comes from the compiler.
6. **Windows.** No probe ran there. WP-51 names it as a platform without the
   adapter.

## Changes from the draft

These claims held: a Swift program without dependencies, `libIndexStore` by C,
the scratch folder, the folder as the unit, the other container IDs, argument
labels in IDs, most of the kind table, the `markdown` format, `satisfies`, and
skipped macro expansions. The rest changed:

| Topic | Draft | This record |
| --- | --- | --- |
| Toolchain | 6.4.1 | 6.4.4 |
| Symbol graphs | flags on every module of the build | `swift-symbolgraph-extract`, for the map's modules only |
| Trial run | "about 20 s" | command, time, memory and limits |
| Test build | one build with the tests | after the map; a failure gives a note |
| Xcode | absent | the option `xcode`, `xcodebuild`, one table of two stores |
| Index units | the newest for each file | the union of all |
| Code that a build runs | absent | a table, and a guard |
| `Package.resolved` | written into the project | never written |
| `.build/acu` in git | visible without an ignore rule | ignores itself |
| Clash of IDs | `@<file>:<line>` on all | four steps |
| Extension of an outside type | `String`, one symbol for each block | `Swift/String`, one for all blocks |
| Default implementation | child of its file | child of its protocol, with `overrides` to the requirement |
| `main.swift` | its calls dropped in silence | a symbol, and an entry |
| Implicit initializers | no symbol, calls dropped in silence | a symbol |
| Implicit occurrences | all dropped | dropped for macros only |
| Computed properties, observers, `lazy`, wrappers, key paths | no edge | `calls` |
| A case with a payload | no edge | `calls` and `field_type` |
| What no edge shows | a line in the limits | counted notes |
| Inherited docs from outside | not considered | dropped |
| Test helpers | the body only | followed |
| Inherited, private and extension tests | wrong or absent | as `swift test list` names them |
| Default subcommands, groups, aliases | no rule | rules 3, 5 and 7 |
| `vapor` | wrong paths in silence | the table above |
| SwiftUI `@main` | no plugin "on Linux" | a note, on every platform |
| Plugins | one file | one file each |
| Fixture | one for all steps | one for each step |

## Corrections to the later issues

1. **WP-42 (#150), skeleton.** Split it: the parts of PR #81 that it needs hold
   about 900 lines of Swift, before tests, the image and the workflow.
   - 42a: `Package.swift`, `Dockerfile`, `pins`, workflow, manifest, protocol,
     JSON, globs, plugin stubs in `Sources/AcuSwift/Plugins/`, test harness.
   - 42b: the build of the map's targets, `Package.resolved`, the `.gitignore`,
     the stored compiler arguments, containers, `corpus/swift/`,
     `examples/swift-argument-parser/atlas.yaml`, `docs/adapters/swift.md`.

   Reword "a file in the mapped project cannot run as code of the adapter": the
   build runs manifests, plugins and macros. The test shows that the adapter
   loads no library and starts no program from the mapped folder, and passes none
   of the flags that weaken a protection. Replace "the latest LTS release" with
   6.4.4. Add the line on standard error that names plugins and macros.
2. **WP-43 (#151), symbols.** Add `swift-symbolgraph-extract` with the second try
   at `internal`, places from the index store, each row of the ID table, one
   symbol for each extended outside type, implicit initializers, and the
   top-level code symbol. The ID test also runs on `NIOCore` and Vapor from
   scratch clones.
3. **WP-44 (#152), docs.** Add `Warning`, `Tip`, `Experiment`, the `>` form, any
   case, inherited docs, private docs from the source, `@available`, and the
   `.docc` root article.
4. **WP-45 (#153), types and calls.** Split it: "types and modules" (fixture
   `types`), then "calls and property code" (fixture `calls`). Each checks 30
   random edges. Change "imports between modules" to folders. "A confidence"
   means `exact` for each edge.
5. **WP-69 (#194), Xcode and the test build.** Add
   `adapters/swift/Sources/AcuSwift/XcodeGuard.swift`, `IndexStore.swift` and
   `docs/adapters/swift.md` to the owned files. Add criteria: a step that
   `allow` lacks stops the run before the build, with a test for each kind of
   step; the union of two stores, shown with an `#if os(iOS)` and an
   `#if os(macOS)` method; `swiftBuild: false`; a bridging header; and no run
   passes a symbol graph flag.
6. **WP-46 (#154), tests.** It now also waits for WP-69, which builds the test
   targets. Add criteria: helpers at any depth, inherited tests, private
   methods, tests in extensions and nested suites, and names as
   `swift test list` prints them.
7. **WP-47 (#155), `swift-main`.** Change the first criterion: a `@main` type
   whose `main()` comes from a library gives a note, not an entry.
8. **WP-48 (#156), `argument-parser`.** Add criteria: `groupedSubcommands`,
   computed configurations, a second entry for a default subcommand, a command
   with two parents, and the library's kebab case.
9. **WP-49 (#157), `vapor`.** Add criteria: each row of the Vapor table, and a
   run on a scratch app against the real Vapor.
10. **WP-50 (#158), proof.** It waits for WP-69, as the scrum says. Add a
    criterion for `examples/lending-swift/counts.json`. The Linux counts go to
    the snapshot, because macOS gives others.
11. **WP-51 (#159), release.** Add `cli/src/cache.rs` (the Swift version, and
    Xcode's, join the key) and `cli/src/studio/setup.rs` (the reason in
    restricted mode) to the owned files. Change the criterion on runners: Swift
    builds no macOS program on Linux, so a macOS runner builds that archive's
    adapter, and the Windows archive carries none. On Linux,
    `--static-swift-stdlib` gives one program of 73 MB that needs only the
    system's C and C++ libraries. `acu doctor` checks Swift 6.4, `libIndexStore`
    and `swift-symbolgraph-extract`, and Xcode when the config asks for it.

[docc-links]: https://www.swift.org/documentation/docc/linking-to-symbols-and-other-content
[docc-docs]: https://www.swift.org/documentation/docc/writing-symbol-documentation-in-your-source-files
[docc-asides]: https://www.swift.org/documentation/docc/other-formatting-options
[se0281]: https://github.com/swiftlang/swift-evolution/blob/main/proposals/0281-main-attribute.md
[se0303]: https://github.com/swiftlang/swift-evolution/blob/main/proposals/0303-swiftpm-extensible-build-tools.md
[se0382]: https://github.com/swiftlang/swift-evolution/blob/main/proposals/0382-expression-macros.md
[attributes]: https://docs.swift.org/swift-book/documentation/the-swift-programming-language/attributes/
[xcode-phases]: https://developer.apple.com/documentation/xcode/customizing-the-build-phases-of-a-target
[xctest]: https://developer.apple.com/documentation/xctest/defining-test-cases-and-test-methods
[testing-define]: https://developer.apple.com/documentation/testing/definingtests
[testing-suites]: https://developer.apple.com/documentation/testing/organizingtests
[testing-params]: https://developer.apple.com/documentation/testing/parameterizedtesting
[ap-commands]: https://github.com/apple/swift-argument-parser/blob/1.8.2/Sources/ArgumentParser/Documentation.docc/Articles/CommandsAndSubcommands.md
[vapor-routing]: https://docs.vapor.codes/basics/routing/
[vapor-controllers]: https://docs.vapor.codes/basics/controllers/
[vapor-websockets]: https://docs.vapor.codes/advanced/websockets/
