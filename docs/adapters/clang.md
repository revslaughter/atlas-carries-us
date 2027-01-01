# The Clang adapter

This file holds the decisions and the limits of the Clang adapter,
`adapters/clang`, which reads C++. [`../adapters.md`](../adapters.md) holds
what every adapter shares: the protocol, the tests, and how to ship an
adapter. [`../plans/phase-6-clang.md`](../plans/phase-6-clang.md) records the
design and the answers to the open questions of issue #22.

## C++ (done)

The adapter runs on Python 3.12 or later with the standard library alone,
and reads code with libclang, the stable C interface of the Clang compiler.
libclang parses each file and binds each name, so a call that binds gives an
`exact` edge. The adapter runs no CMake, no compiler and no code under
analysis, and it downloads nothing. On fmt the counts sit in
`examples/fmt/counts.json`.

### Run it

1. Install libclang from LLVM 17 or later, and the headers that belong to
   it: `libclang1-22` and `libclang-common-22-dev` on Debian. The tests run
   with LLVM 22.1.8. The code also needs the C++ library's headers, such as
   `libstdc++-12-dev`.
2. The adapter looks for libclang in the usual folders. The environment
   variable `ACU_LIBCLANG` names the library file when it sits elsewhere.
   No setting in `atlas.yaml` can name it, because a config may come with
   code that nobody has checked. For the same reason, `acu` starts Python
   with `-P`, so that a file such as `json.py` in the current folder never
   runs, and the adapter runs no `llvm-config` from that folder. The flag
   `--libclang` prints the version and the file of the library that the
   adapter loads; `acu doctor` uses it.
3. `adapters/clang/Dockerfile` holds the pinned tools, and
   `adapters/clang/check.sh` runs every check in it:

   ```sh
   docker build -f adapters/clang/Dockerfile -t acu-adapter-clang .
   docker run --rm -v "$PWD:/workspace" -w /workspace acu-adapter-clang \
     bash adapters/clang/check.sh
   ```

   `UPDATE_GOLDEN=1` before `bash adapters/clang/check.sh` rewrites the
   golden file; read the diff after.

### What it reads

1. Every C++ file under the root that `include` and `exclude` allow: sources
   (`.cc`, `.cpp`, `.cxx`, `.c++`, `.C`), headers (`.h`, `.hh`, `.hpp`,
   `.hxx`, `.h++`, `.H`) and the parts that a header includes (`.inl`,
   `.ipp`, `.tpp`, `.tcc`, `.txx`). It skips folders whose names start with
   a dot, `build`, `cmake-build-*`, `CMakeFiles`, `_deps` and
   `node_modules`, and follows no link.
2. `compile_commands.json` at the root, which holds each file's flags. CMake
   writes it with `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`; Bear writes it for
   other build tools. When it lists a file twice, the first entry counts. A
   source file that it lacks takes the flags of the nearest file.
3. Each source file forms a unit. A header that no unit includes gets parsed
   on its own.
4. Only flags on a list reach Clang: include folders, defines, forced
   includes, the language version, the target, and those that switch a part
   of the language on or off. A flag that loads a plugin never passes.
5. The project's name from `project(...)` in `CMakeLists.txt`, else from the
   root folder.

The adapter takes these options in `atlas.yaml`, with paths from the root:

```yaml
languages:
  - adapter: clang
    root: ../server
    options:
      compileCommands: out/debug   # C++: the file, or the folder that holds it
      includeDirs: [include]       # C++: folders for #include, without a database
      defines: [USE_TLS=1]         # C++: macros, without a database
      std: c++20                   # C++: the version, without a database (default c++20)
      flags: [-fno-exceptions]     # C++: more flags for every file
```

### Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The project | `cpp:proj:<name>` | `package`, "project" |
| A folder: the unit | `cpp:dir:<path>` | `directory`, "folder" |
| A file | `cpp:file:<path>` | `file`, "header", "source file" or "file" |

A namespace makes no container. It often spans the whole project, while
people find C++ code by folder. The word "file" stands for a part, or for a
source file that another file includes.

A symbol ID joins the namespaces and the symbol's path:
`cpp:lending#Library.borrow`. `<global>` stands for the global namespace,
and `<anonymous>` for a namespace without a name. An inline namespace stays
out, as callers do not write it: fmt's `format` takes `cpp:fmt#format`. A
second declaration of one path, such as an overload, gains
`@<file>:<line>`; the first, in file and line order, keeps the plain ID. A
specialization keeps its arguments: `cpp:lending#ItemName<Book>`. When code
specializes one member of a class template, as `Box<char>::put` does, the ID
holds the arguments too (`cpp:lib#Box<char>.put`), and `parent` names the
class template.

A function that a header declares and a source file defines makes one
symbol. Its `parent` names the header, and its `location` the definition.

### Symbols

| C++ | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class", "class template" |
| `struct`, `union` | `struct` | "struct", "union", and each with "template" |
| A specialization | `class`, `struct`, `function` or `method` | "explicit specialization", "partial specialization" |
| `enum`, its constants | `enum`, `constant` | "enum", "enum class"; "enumerator" |
| `concept` | `trait` | "concept" |
| `using`, `typedef` | `type_alias` | "type alias", "alias template", "typedef" |
| A function | `function` | "function", "function template", "operator" |
| A member function | `method` | "member function", "static member function", each with "template"; "operator", "conversion operator", "destructor" |
| A constructor | `constructor` | "constructor", "constructor template" |
| A data member | `field` | "data member", "static data member" |
| A variable | `variable`, or `constant` when `const` | "variable", "constant", "static constant", "variable template" |
| A macro | `macro` with parameters, else `constant` | "function-like macro", "macro" |

- `exported` holds for a name that a header declares, with external linkage,
  outside every `private` part.
- The members of a class or union without a name belong to the class around
  it. At namespace level no class surrounds it, so the map shows the
  variable, as in `struct { int width; } config;`, without the members. A
  note of the run counts them.
- A source file may define members of a class that the map leaves out, as
  with `root: src` and the headers in `../include`. Their IDs keep the name
  of the class, as in `cpp:lib#Cache.put`, and their `parent` names the
  source file. `exported` still follows the header. The class itself, and the
  edges to its type, stay out. A wider `root` or `include` adds them.
- `typedef struct Tag { ... } Tag;` makes one symbol.
- A macro that guards a header makes none.

### Edges

| Edge | Comes from |
| --- | --- |
| `calls`, `exact` | A call that Clang resolved, constructors and operators included; the use of a function-like macro. A call of a template's instance points at the template. |
| `calls`, `heuristic` | A function that the code names without a call, such as a callback; a call in a template that waits for a parameter, when one function alone fits by name and number of arguments, such as `Base<T>::parse(ctx)`. |
| `extends` | Each base class of the map. Others go to `satisfies`. A base that depends on a template parameter leads to the matching partial specialization. |
| `overrides` | A virtual function and the one it overrides. |
| `imports` | `#include` between two folders. |
| `field_type`, `param_type`, `return_type` | The types that a declaration names as written. |

Clang names the primary template for a base such as `formatter<std::tm,
Char>` that depends on a parameter. The adapter compares the arguments with
each partial specialization of the map and takes the most specialized one
that fits. It does the same for an object of such a type. A parameter of a
specialization also stands for a value, a size of an array or a template.
When the arguments cannot tell, as with a number as a whole argument or
`enable_if_t<...>` and no other fit, the edge stays at the primary template,
and a note of the run counts the case. The adapter cannot check a
constraint. When a specialization with a `requires` clause or a constrained
parameter may fit, the edge stays too, and the note counts it. A more
specialized one without a constraint still wins.

`externalImports` holds the first part of each `#include` that leads out of
the project, such as `boost`. The headers of C, C++, POSIX and Windows stay
out. So does a file under the root that the map does not show, such as
`detail/table.inc` or a vendored copy of a library, and an `#include` that
starts with `./`, `../` or an absolute path.

### Docs

Doxygen comments (`///`, `//!`, `/** */`, `/*! */`, `///<`) become the normal
form. The adapter reads `\brief`, `\param`, `\tparam`, `\return`, `\retval`,
`\throws`, `\see`, `\since`, `\deprecated`, `\note` and its kin, `\code`,
`\verbatim`, `\ref`, `\link`, the commands for one word (`\c`, `\p`, `\b`,
`\e`), the same with `@`, Markdown, and common HTML tags. Names such as
`Library::borrow` and `borrow()` link to their symbols.

- The comment in the header wins over the one at the definition.
- `\copydoc` copies the doc it names, and a function without a comment
  takes the one of the function that it overrides. A tag `inherited` says
  where the text came from.
- `\file` gives the doc of a file, `\dir` of a folder, and `\mainpage` of
  the project.
- `[[deprecated("...")]]` sets `deprecated`.
- `format` says `markdown`, because the data format has no name for Doxygen.

### Tests and entry points

A file counts as a test when it matches the request's `tests` globs, or by
default when it sits in `test` or `tests` or bears a name such as
`x_test.cc`. The adapter reads GoogleTest (`TEST`, `TEST_F`, `TEST_P`,
`TYPED_TEST`), Catch2 and doctest (`TEST_CASE`, `SCENARIO` and kin). Builds
often download these frameworks, so the adapter carries small stand-in
headers, which it uses when Clang finds no real ones. Test code makes no
symbols and no edges.

The plugin `cpp-main` lists each program: a `main` at global scope, or
`wmain`, `WinMain` and `wWinMain`. The program takes the name of its file,
or of its folder when the file bears the name `main.cc`.

### Limits

Each run repeats the main ones in its notes, with the number of call sites
that resolved and the first error of the units that have one, with the file
and line that hold the error. When `-include` or `-imacros` of a unit names a
file outside the root, the note gives the place of its error without Clang's
message, which may quote that file.

1. The map shows one configuration. Code that the preprocessor removes does
   not appear, and when two units read one header under different flags, the
   first unit in path order wins.
2. Without a build, a header that the build writes or fetches may lack.
   Clang then guesses at the types behind it, and some code goes missing.
3. The adapter reads no response files (`@flags.rsp`) and no flags in
   MSVC's style (`/I`), and skips `.c` files; issue #23 adds C.
4. C++20 modules (`import`, `export module`) do not resolve.
5. A call through a function pointer, a `std::function` or another object
   makes no edge. A virtual call points at the declared function; the
   viewer follows `overrides` from there.
6. In a template, a call that several functions fit makes no edge. On fmt,
   three calls in ten stay open this way.
7. Initializers of variables and data members make no calls, and neither do
   destructors that run at the end of a scope.
8. When two source files define one function, as for two systems, the
   symbol points at one of them.
9. A function that a macro writes shares the macro's place, and a name that
   a macro builds, such as a specialization's arguments, may show less than
   the source means.
10. Plain comments (`//`) do not count as docs, and a comment on a namespace
    gets lost, because a namespace makes no symbol.
11. Boost.Test and other test frameworks do not count.
12. The program's name comes from its file, not from the build, which may
    give it another one.
13. A header without an extension stays out.
14. The adapter parses one unit after another. A large project takes
    minutes; `include` and `exclude` narrow the run.
