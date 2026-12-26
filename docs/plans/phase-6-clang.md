# Plan: phase 6, the Clang adapter for C++

This plan turns issue #22 (WP-15) into work. Read `AGENTS.md`,
`docs/schema.md`, `docs/adapters.md` and issue #22 first. It corrects the
issue's proposal where the proposal falls short, answers its open
questions, and records each choice. `docs/adapters/clang.md` describes the
adapter as built.

An early start of the code (draft PR #82, 11 December 2026) came before this
record on the branch. This record replaces the choices of that start; the
code that follows it rewrites most of those files.

## Decisions

1. **Python on libclang's C API.** The adapter, `adapters/clang`, runs on
   Python 3.13 with the standard library alone, and loads libclang with
   `ctypes`. LLVM keeps the C API stable, so one adapter reads code with any
   LLVM from 17 on. Two other ways lost:
   - LibTooling, the C++ API, gives more detail. It needs a compile against
     LLVM's own headers for each platform, a binary of about 100 MB, and
     changes with each LLVM release.
   - `clang -Xclang -ast-dump=json` writes the whole tree of every system
     header for each unit, and LLVM promises no stable form for it.
2. **Parse only.** libclang parses and resolves names. The adapter runs no
   CMake, no compiler and no code under analysis, and downloads nothing.
   Compile flags come from the project, which may hold hostile code, so an
   allow-list decides which flags reach Clang: include folders, defines,
   the language version and a few of their kind. A flag that loads a plugin
   never passes. No option in a config names the libclang library; only
   the environment variable `ACU_LIBCLANG` does. The launcher passes `-P` to
   Python, which otherwise loads modules from the current folder first.
3. **`compile_commands.json` gives the flags.** The adapter reads it at the
   root, or where the option `compileCommands` says. Without one, the
   options `includeDirs`, `defines`, `std` and `flags` stand in, and a note
   says so. A file that the database lacks takes the flags of the nearest
   file that it holds.
4. **No change to the data format.** Every C++ word goes to `languageKind`.
5. **Heuristic edges for templates.** Clang leaves a call open when it
   depends on a template parameter. The adapter then counts the arguments:
   when one candidate alone fits, it writes a `heuristic` edge, and none
   otherwise. fmt shows why this pays: of about 4,250 call sites, some 650
   resolve this way.

## Answers to the open questions

1. **One Clang adapter for C and C++: yes.** The folder takes the name
   `adapters/clang`, and the program `acu-adapter-clang`. This work package
   reads C++ only. Issue #23 adds C to the same folder; the container IDs
   start with the language tag, `cpp`, so C can take its own.
2. **Code that the preprocessor removes: a limit.** The map shows one
   configuration, the one that the flags select. Where two units read one
   header under different flags, the first unit in path order wins. The
   notes of each run say so.
3. **Clang 22.1.8, from apt.llvm.org.** LLVM has no long-term release. The
   server keeps only the newest build of a branch still in work, so a pin to
   one would break; 22.1.8 closes the newest finished branch. The image
   installs `libclang1-22` for the library, `libclang-common-22-dev` for
   Clang's own headers (`stddef.h` and kin), and `libstdc++-12-dev` and
   `libc6-dev` for the system's. Clang finds the last two by itself, through
   the installed GCC. The `Dockerfile` checks the repository's signing key
   against a pinned hash.

## Containers, IDs and places

1. **The project** makes one container (`cpp:proj:<name>`), each folder a
   unit (`cpp:dir:<path>`), and each file a file container. Folders, not
   namespaces, make the units: a namespace often spans the whole project,
   as in fmt, and people find C++ code by folder.
2. **IDs** come from qualified names: `cpp:<namespaces>#<Class.member>`,
   for example `cpp:lending#Library.borrow`. `<global>` stands for the
   global namespace and `<anonymous>` for one without a name. An inline
   namespace, such as `fmt::v12`, stays out, because callers do not write
   it. A second declaration of one name gains `@<file>:<line>`
   (`docs/schema.md`, section 3).
3. **A header and its source file make one symbol.** The parent names the
   header that declares it, since a reader looks there; the location names
   the definition, since an edge's line names a line of that file.
4. **`exported`** holds for a name in a header with external linkage that no
   `private` hides.
5. **A template makes one symbol.** Its instances point back at it. A
   partial or explicit specialization makes a symbol of its own, with its
   arguments in the name.
6. **A class without a name** gives its members to the class around it.

## Edges

`calls`, `extends`, `overrides`, `imports` (between folders, from
`#include`), `param_type`, `return_type` and `field_type`. C++ has no word
for "implements", so a base class always gives `extends`. A base outside the
map goes to `satisfies`. A call that Clang resolves counts as `exact`; a
function that the code names without a call, such as a callback, counts as
`heuristic`. The use of a function-like macro counts as a call. A call
through a pointer makes no edge.

## Docs

Doxygen comments in every form (`///`, `//!`, `/** */`, `/*! */`, `///<`)
become the normal form. The parser reads the commands with `\` and `@`,
Markdown, and the common HTML tags. The comment in the header wins over the
one at the definition. A method without a comment takes the one of the method
that it overrides, with a tag that says so. The schema lists no format named
`doxygen`, so `format` says `markdown`; a value of its own could follow
later as an added one.

## Tests and entry points

1. GoogleTest, Catch2 and doctest, by their macros. The projects' tests
   often include a framework that a build downloads. So the adapter carries
   small stand-in headers, searched last, which let the bodies parse.
2. The one plugin, `cpp-main`, lists each program's `main`, named after its
   file, or after its folder for a `main.cc`. Plugins for gRPC, Crow,
   Drogon and CLI11 can follow.

## Corrections to the proposal

1. The schema has no container kind "project" and names the type edges
   `field_type`, `param_type` and `return_type`.
2. Clang's own identifiers (USRs) do not serve as IDs: they are long, and
   they repeat for two programs' `main`. The adapter uses them only to join
   declarations.
3. Object-like macros take `kind: "constant"` and function-like ones
   `kind: "macro"`, so that the viewer lists each with its like.

## Fixture and tests

`adapters/clang/testdata/fixture` holds an invented lending library that
uses every feature above. `python3 -m unittest` checks the golden file, two
runs that agree byte for byte, the schema, IDs that differ and resolve,
sorted lists, named facts, and the parts. `examples/lending-cpp` maps the
fixture through `acu`.

## Corpus

`corpus/cpp/fmt`: the fmt library (`github.com/fmtlib/fmt`, MIT), pinned at
12.2.1. It leans hard on templates, overloads and macros, and its tests use
GoogleTest.

## Build and pins

`adapters/clang/Dockerfile` pins the Python image by digest and LLVM's
packages by exact version; `adapters/clang/pins` keeps them in step.
`.github/workflows/adapter-clang.yml` runs `check.sh` in that image. The
main `Dockerfile` and the release archives wait for a later issue, as issue
#22 says.

## Risks

1. **Missing headers.** Without a build, a generated or third-party header
   may lack, and Clang then guesses at types. The notes count the units
   with errors and quote the first.
2. **Time.** Clang parses each unit with every header it includes, on one
   core: fmt takes about 15 seconds, and a project of a thousand units
   takes many minutes.
