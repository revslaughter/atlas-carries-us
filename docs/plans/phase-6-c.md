# Plan: phase 6, C in the Clang adapter

This plan holds the design of C support in the Clang adapter,
`adapters/clang`. It turns issue #23 (WP-19) into work, and WP-26 to WP-31
(issues #134 to #139) build it. Read `AGENTS.md`, `docs/schema.md`,
`docs/adapters/clang.md` and [`phase-6-clang.md`](phase-6-clang.md) first.
The plan corrects the proposal of the issue, answers its open questions, and
records the measurements behind each choice.

Each number below comes from a prototype on LLVM 22.1.8, the version that
`adapters/clang/Dockerfile` pins. The prototype changed a copy of the adapter
and never entered this repository.

## Decisions

1. **One adapter reads both languages.** The C rules get modules of their own
   beside the C++ ones. `phase-6-clang.md` settled this; the trial below
   supports it.
2. **The reader stays libclang 22.1.8**, under the Apache License 2.0 with
   LLVM exceptions. Two others lost:
   - tree-sitter reads C without its headers, but binds no name. It cannot
     tell which of two `static` functions a call means.
   - `clang -ast-dump=json` lost for C++ already, for the reasons that
     `phase-6-clang.md` gives.
3. **C takes the language tag `c`** in every ID and in each `language` field.
4. **C units decide first.** The adapter parses C units before C++ ones, so a
   header that both read holds C symbols. Without a C unit, the output stays
   the same, byte for byte.
5. **IDs name the file.** C has no namespaces, and one project often holds
   several programs. The path in the ID drops its extension.
6. **Calls through pointers follow the stores.** A call through a field or a
   variable points at each function that the code stores there, as a
   `heuristic` edge.
7. **Plain comments count as docs**, when they stand directly above a
   declaration. C code seldom uses Doxygen.
8. **No change to the data format**, and no new dependency.
9. **C waits behind an option until WP-31.** The Clang adapter ships in the
   release already, so a half-built C step would reach readers. Worse, a
   shared header would lose its C++ symbols before WP-27 writes the C ones.
   Until WP-31, the adapter reads `.c` files only when the config sets
   `experimentalC: true`, so each C test sets it. WP-31 removes the option from
   the adapter, the examples and the tests. After that, `exclude` leaves C
   files out.

## The trial

The script parses each `.c` file of a project and counts every cursor in the
project's own files. Run it in the root of this repository:

```sh
docker build -f adapters/clang/Dockerfile -t acu-adapter-clang .
git clone --depth 1 --branch v1.5.1 https://github.com/redis/hiredis out/hiredis
docker run --rm -i --network none -v "$PWD/adapters/clang:/adapter:ro" \
  -v "$PWD/out/hiredis:/project:ro" acu-adapter-clang python3 -P - <<'PY'
import resource, sys, time
from pathlib import Path

sys.path.insert(0, "/adapter")
from acu_adapter_clang import libclang

lib, root, start = libclang.Lib(), Path("/project"), time.time()
index = lib.clang_createIndex(0, 0)
units = cursors = failed = 0
for path in sorted(root.rglob("*.c")):
    args = ["-x", "c", "-std=gnu17", f"-working-directory={root}", "-I."]
    tree, errors = lib.parse(index, str(path), args)
    units, failed = units + 1, failed + bool(errors)
    left = [
        c
        for c in lib.children(lib.clang_getTranslationUnitCursor(tree))
        if (root / lib.location(c)[0]).is_relative_to(root)
    ]
    while left:
        cursors += 1
        left += lib.children(left.pop())
    lib.clang_disposeTranslationUnit(tree)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
print(f"{units} units, {failed} with errors, {cursors} cursors, {time.time() - start:.1f} s, {peak} MiB")
PY
```

It prints `25 units, 12 with errors, 131135 cursors, 3.2 s, 96 MiB`; the time
varies by some tenths of a second. Each of the 12 units lacks a header of another project, such as
`openssl/ssl.h` or `uv.h`. No unit lacks a header of hiredis itself.

The prototype then wrote a whole map: containers, symbols, docs and edges.
Each row shows the slowest of several runs. The projects without a version
stand at these commits: cJSON `6d9f244`, jansson `f459496`, finit `550d732`,
libuv `44a2832`, Redis `adc5956`, curl `9f00bb2`.

| Project | Units | Symbols | Time | Peak memory |
| --- | --- | --- | --- | --- |
| hiredis 1.5.1 | 25 | 1,125 | 3.2 s | 125 MiB |
| cJSON | 76 | 243 | 6.0 s | 107 MiB |
| jansson | 41 | 665 | 2.8 s | 99 MiB |
| finit | 82 | 2,518 | 9.3 s | 117 MiB |
| libuv | 317 | 5,048 | 73.5 s | 161 MiB |
| Redis, `src` alone | 138 | 14,195 | 50.5 s | 250 MiB |
| curl, `lib` and `include` | 218 | 8,379 | 33.7 s | 173 MiB |

**The limits for hiredis: 60 seconds and 512 MiB** for one run of the
adapter. That leaves room for a slower machine and for the parts that the
prototype lacks. A run past either limit fails its step.

## What the Clang adapter gives already

| Part | Use for C |
| --- | --- |
| `__main__.py`, `globs.py` | No change: protocol 1, errors, the file filter. |
| `libclang.py` | More bindings; the calls of today stay. |
| `docs.py` | No change: Doxygen comments mean the same in C. |
| `source.py` | No change: header guards, the text behind a cursor. |
| The flag allow-list in `project.py` | No change. |
| The launcher, `Dockerfile`, `pins`, `check.sh` and workflow | C headers of the system come with `libc6-dev`. The path filters and `check.sh` gain the C examples. |
| `schema_check.py` and the tests' harness | One golden file for each fixture folder, in place of one alone. |

These parts change:

1. `project.py` lists `.c` files, gives each unit a language, and splits the
   option `std`.
2. `walk.py` passes the unit's language to Clang, in place of a fixed
   `-x c++`, and leaves C declarations and bodies to a C module.
3. `extract.py` takes the language tag from the symbol's file, in place of a
   fixed `cpp`, and writes one container tree for each language.
4. `plugins.py` gives `cpp-main` the C++ files alone. `extract.py` runs it
   before `c-main`, and hands both one set of taken entry point IDs.
5. `acu-adapter.json` takes the title "C and C++" and the plugin `c-main`.

**These C++ facts stay:**

1. The golden file of the C++ fixture, and the counts of `fmt`.
2. The IDs, with `<global>` for the global namespace. A C program changes no
   entry point ID of a C++ one.
3. `exported`, which stays false for a `static inline` function.
4. Plain comments, which count as docs in C alone.
5. A call through a pointer, which makes no edge in C++.
6. The order of the C++ units, which decides who describes a header.
7. A project without C files gets one entry in `meta.adapters`, as today.

The prototype proved that this works. With its C rules in place, the maps of
`fmt` (2,690 symbols, 3,156 edges) and of the C++ fixture matched the maps of
the merged adapter, byte for byte.

## C or C++

The adapter gives each file one language.

1. **Source files.** `.c` means C. `.cc`, `.cpp`, `.cxx`, `.c++` and `.C` mean
   C++. [GCC](https://gcc.gnu.org/onlinedocs/gcc/Overall-Options.html) and
   Clang use the same names.
2. **The compile command wins for a `.c` file.** With `-x c++`, or with a
   compiler whose name ends in `++`, the file counts as C++.
   [`g++` reads `.c` as C++](https://gcc.gnu.org/onlinedocs/gcc/Invoking-G_002b_002b.html)
   unless `-x` says otherwise. The adapter reads `-x` for this choice, and
   still passes its own `-x` to Clang.
3. **A header takes the language of the first mapped unit that reads it.** C
   units run first, then C++ units, each group by path. So a header that C
   code can read counts as C. The rule covers `.h` and every other file that a
   unit includes. `.hh`, `.hpp`, `.hxx`, `.h++` and `.H` always mean C++.
4. **A `.h` file that no mapped unit reads** gets parsed as C, when the project
   maps a C source file, or when it maps no source file and its tests hold a C
   one. The adapter then looks at the lines that the preprocessor kept.
   A line that starts with `class X`, `namespace X`, `template <` or
   `public:`, a name that starts with `std::`, or an `#include` of a header
   that only C++ has, such as `<string>`, marks C++. The adapter then parses
   the file again as C++. GitHub's Linguist tells the two apart by
   [much the same patterns](https://github.com/github-linguist/linguist/blob/main/lib/linguist/heuristics.yml).
   In every other project the file counts as C++, as today.
5. **A header under both languages** keeps the symbols of its C reading. A C++
   unit adds nothing at a place where a C unit found a declaration: the same
   file, offset and name. Its calls point at the C symbol. A declaration that
   only C++ sees, inside `#ifdef __cplusplus`, keeps a `cpp:` ID.
6. **Tests run last** in a project with C code, after the headers of rule 4, and
   never pick a language. So a new test file renames nothing where the project
   maps a source file. A project without C code keeps the order of today.

Rule 4 found both C++ headers among the 27 `.h` files of hiredis, and none by
mistake among the 268 of curl, the 42 of libuv and the 344 of Redis with its
dependencies. The text alone, without the preprocessor, marked 28 more
headers of Redis: they hold `namespace` inside `#ifdef __cplusplus`. The
number of parse errors does not help: hiredis's `adapters/qt.h` gives 5 errors
as C and 20 as C++, because the machine holds no Qt headers.

On hiredis, `examples/example-qt.cpp` reads five headers that C units read
too. Without rule 5, 11 functions appeared twice, `hi_malloc` among them.

### Flags

1. The option `std` takes one value or a list. A value such as `c17` or
   `gnu11` goes to C units, and one such as `c++20` to C++ units. C defaults
   to `gnu17`, which
   [Clang also uses](https://clang.llvm.org/docs/UsersManual.html).
2. A file that the database lacks takes the flags of the nearest file **of
   its own language**. A `-std` of the other language never reaches a unit.
3. For C units the adapter adds two kinds of flag:
   - `-fparse-all-comments`, so that Clang attaches plain comments.
   - `-Wno-implicit-function-declaration`, `-Wno-implicit-int`,
     `-Wno-int-conversion`, `-Wno-incompatible-pointer-types` and
     `-Wno-return-mismatch`. Clang calls these errors today, and old C code
     relies on them.
4. A `.c` file that another file includes, and that the database lacks, makes
   no unit of its own. hiredis's `async.c` includes `dict.c`.
5. Any file under the root that a C unit includes belongs to the map when
   `include` and `exclude` allow it, whatever its extension. Redis keeps its
   command table in `commands.def`.
6. The default globs for tests gain `**/test.c` and `**/tests.c`.

## Containers

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The project | `c:proj:<name>` | `package`, "project" |
| A folder: the unit | `c:dir:<path>` | `directory`, "folder" |
| A file | `c:file:<path>` | `file`, "header", "source file" or "file" |

1. People find C code by folder, as they do C++ code.
2. **A mixed project makes two trees**, one for each language. A folder that
   holds both languages makes two units with one path. The C unit then adds
   the language to its name, as in `examples (C)`, and the C++ unit keeps its
   own. No other C unit carries that addition.
3. A mixed project writes two entries in `meta.adapters`, both with the name
   `clang`: one with `language: "c"`, one with `language: "cpp"`, each with
   its own notes. `acu` finds the root of a unit through the entry of its
   language (`cli/src/assemble.rs`), so one entry for both would give wrong
   paths to the regions.

## Symbols and IDs

An ID joins the file's path from the repository root, without its extension,
and the symbol's path: `c:<path>#<name>`. TypeScript's IDs follow the same
idea (`docs/schema.md`, section 3).

| Case | IDs |
| --- | --- |
| Two `static` functions of one name, in `src/books.c` and `src/readers.c` | `c:src/books#compare`, `c:src/readers#compare` |
| `redisCommand`, which `hiredis.h` declares and `hiredis.c` defines | `c:hiredis#redisCommand`, one symbol |
| `typedef struct redisReply { … } redisReply;` | `c:hiredis#redisReply`, one symbol |
| `struct node { … };` and `typedef struct list node;`, two things of one name | `c:src/list#struct node`, `c:src/list#node` |
| `struct timer { … };` and a function `timer()` | `c:src/clock#struct timer`, `c:src/clock#timer` |
| A `struct` with a tag and no `typedef` of that name | `c:sds#struct sdshdr8` |
| A field, a constant of an enum | `c:hiredis#redisReply.integer`, `c:src/book#enum genre.POETRY` |
| A constant of an enum without a name | `c:src/book#MAX_LOANS` |
| A field inside a `struct` without a name | `c:async#redisAsyncContext.ev.addRead` |
| `main` of two programs | `c:examples/example-ae#main`, `c:examples/example-glib#main` |

1. **Tags carry their keyword.** C keeps
   [tags and ordinary names apart](https://www.open-std.org/jtc1/sc22/wg14/www/docs/n3220.pdf)
   (C23, N3220, section 6.2.3), so one file may use a name for both. A
   `typedef` that gives a tag its own name merges with it, and the keyword
   drops out.
2. **A header and its source make one symbol.** The parent names the header
   that declares it, first the one with the source file's stem. The location
   names the definition. The path in the ID names the header, too.
3. **No extension in the path.** Of 122 functions in hiredis that a header
   declares, 113 sit in a source file of the same folder and stem. Such an ID
   survives when the declaration moves between `net.h` and `net.c`.
4. **One name in several files.** A declaration joins the definition when one
   unit reads both. Otherwise it joins by name, when the project holds one
   external definition of that name. hiredis needs this: `net.c`, `async.c`
   and `ssl.c` each declare `__redisSetError` by hand. When several files
   define the name, as `main` or the parts for two systems, each keeps its
   own symbol, and the declaration keeps one too.
5. **A tentative definition counts as the definition.** `int count;` at file
   scope defines `count` (N3220, section 6.9.3), though libclang says that it
   does not. Without this rule, the location would name an `extern` line.
6. **An external name that no file defines** makes no symbol when only a
   source file declares it, as with `extern char **environ;`. It belongs to a
   library.
7. **An opaque type** belongs to the header with its `typedef`, and its fields
   to the source file that lists them. The fields count as not exported.
8. **A `struct` or `union` without a name** follows its place:
   - In a field with a name, its members go below that field.
   - In a field without a name (C11), its members go to the type around it.
   - Behind a `typedef`, also one of a pointer, its members go below the
     `typedef`.
   - In a variable at file scope, its members stay out, and a note counts
     them, as in C++. The viewer finds no item for a member of a variable.
9. **A clash that remains** takes the suffix `@<file>:<line>`, and the first
   in file and line order keeps the plain ID, as in C++. A macro and a
   function of one name end here.

The scheme leaves few suffixes:

| Scheme | hiredis | cJSON | jansson | finit | Redis |
| --- | --- | --- | --- | --- | --- |
| `c:<global>#<name>`, as in C++ | 47 | 5 | 2 | 109 | 130 |
| This one | 0 | 0 | 1 | 1 | 2 |

### Kinds

| C | `kind` | `languageKind` |
| --- | --- | --- |
| Function | `function` | "function" |
| `struct`, `union` | `struct` | "struct", "union" |
| `enum`, its constants | `enum`, `constant` | "enum", "enumerator" |
| `typedef` that merges with no tag | `type_alias` | "typedef" |
| Field | `field` | "member" |
| Variable at file scope | `variable`, or `constant` when `const` | "variable", "constant" |
| Macro | `macro` with parameters, else `constant` | "function-like macro", "macro" |

1. **`exported`** holds for a name that a header declares or defines, `static
   inline` functions included: C callers use them as they use the others. It
   does not hold for a name in a source file alone.
2. **Modifiers**: `static`, `extern`, `inline`, `const`, `volatile`,
   `restrict`, `_Atomic`, `_Noreturn`, `_Thread_local`, `constexpr` and
   `packed`.
3. **Macros** follow the C++ rules, and header guards stay out. One rule
   differs: C looks for `(` right after the name in the text. libclang calls
   a macro object-like when the file removes it later with `#undef`, as
   hiredis does with `CHECK_DELETED()`.
4. Variables and types inside a function make no symbols.

## Docs

1. **Doxygen comments** go through the parser of today and keep the format
   `markdown`. The [Doxygen manual](https://www.doxygen.nl/manual/docblocks.html)
   lists the forms.
2. **Plain comments**, `/* … */` and a run of `//` lines, count under one of
   two conditions:
   - The comment ends on the line above the declaration, without a blank line
     between them.
   - It follows a field, a constant or a macro on the same line.
3. A plain comment takes the format `plain`. Blank lines part its blocks.
   Backslashes and `@` keep their place, since `\r\n` in a comment of hiredis
   means text. A line of `-`, `=`, `*` or `#` alone drops out.
4. **The first comment of a file** describes the file, when a blank line or an
   `#include` follows it. The text from the first paragraph with
   "Copyright", "SPDX-License-Identifier" or "Licensed under" on stays out.
   The same words keep a licence off the first declaration.
5. The comment at the header wins over the one at the definition, as in C++.

Clang attaches comments with the documented flag
[`-fparse-all-comments`](https://clang.llvm.org/docs/UsersManual.html), and
the adapter adds the test for the blank line. Clang alone also attaches a
banner such as `/* ---- helpers ---- */` to the next function, or one comment
to a whole run of macro uses. Of 630 functions, types and macros with
parameters in hiredis, 16 carry a Doxygen comment, 188 any comment that Clang
attaches, and 171 one that passes the test.

## Edges

Each edge points from the user to the thing used.

| Construct | Other common forms | Edge | Confidence |
| --- | --- | --- | --- |
| A direct call, `f(x)` | `(f)(x)`, `(*f)(x)`, `(&f)(x)`; through a macro that names a function, `#define s_malloc hi_malloc` | `calls` | `exact` |
| A call that a macro expands to | Nested macros; a macro from another header | `calls`, from the function that uses the macro | `exact` |
| The use of a macro with parameters | At file scope, as `DEFINE_GETTER(x)`; there a counted note, since no function surrounds it | `calls`, to the macro | `exact` |
| A function named without a call | An argument, as a callback or a registration; a stored value; `return f;` | `calls`, from the function that names it | `heuristic` |
| A comparison, `p == f` | `!=` | none: the code calls nothing here | |
| `(c ? f : g)(x)` | `_Generic(x, int: f, long: g)(x)` | `calls`, to each function that the source names | `heuristic` |
| A call through a field, `o->open(x)` | `o.open(x)`, `(*o->open)(x)`, `t[i].open(x)`, inside a macro | `calls`, to each function stored in that field | `heuristic` |
| A call through a variable, `hook(x)` | An array, `hooks[i](x)`; a local variable; a `static` one | `calls`, to each function stored in that variable | `heuristic` |
| A call without a declaration, which C89 allows | A name that some other file of the project defines | `calls`, when one external definition fits | `heuristic` |
| A call that Clang cannot type, because a header lacks | The callee stands in the text only | `calls`, when the unit declares one function of that name | `heuristic` |
| A call through a parameter, `fn(x)` | A call of a call's result, `find(x)(y)`; a field with no stored function | none, a counted note | |
| A type in a parameter, a result or a field | Pointers, arrays, `const`, function pointers; `struct x`; a `typedef` | `param_type`, `return_type`, `field_type` | `exact` |
| `#include "x.h"` between two folders | Between the trees of C and C++ | `imports` | `exact` |

`#include` of a header outside the project goes to `externalImports`, by the
rules of C++. The headers of C, POSIX and Windows stay out.

### Function pointers and tables of callbacks

The adapter first walks every unit and records each **store**: a function that
lands in a field or a variable. It writes the edges after that.

1. These forms store: a designated initializer (`.open = f`), a positional one
   (`{ f, g }`), nested and array initializers, a compound literal, and an
   assignment with `=`. A cast, a parenthesis, `&` and both sides of `?:` do
   not hide the function. A comparison, `x->proc == f`, stores nothing.
2. A positional value belongs to the field at its position in the type's
   **definition**. libclang may return a forward declaration without fields,
   so the adapter asks for the definition. Without that step, the prototype
   missed the whole command table of Redis.
3. An external variable goes by its name, because each file may declare it
   again. A field goes by its type's definition.
4. **The adapter joins all objects of one type.** `funcs->read` in hiredis
   points at both `redisNetRead` and `redisSSLRead`. The map cannot tell which
   object a call holds, so each such edge counts as `heuristic`. Research
   calls this a field-based analysis
   ([Heintze and Tardieu, 2001](https://doi.org/10.1145/378795.378855)).
5. The adapter sets **no upper limit** on the functions behind one call. The
   largest set in seven projects holds 325 functions, the commands of Redis,
   and that call does run them. Every other set holds 34 functions or fewer.
6. **A table alone makes no edge.** `calls` runs from a function
   (`docs/schema.md`, section 9). When nothing in the project calls through
   the field, a note counts the functions that only a table names.

| Calls through a pointer | hiredis | cJSON | finit | libuv | curl | Redis |
| --- | --- | --- | --- | --- | --- | --- |
| Through a known field or variable | 72 | 26 | 19 | 159 | 977 | 878 |
| … that reach functions of the project | 55 | 0 | 6 | 3 | 161 | 360 |
| … that reach outside functions alone, as `malloc` | 5 | 26 | 0 | 3 | 753 | 0 |
| Through a parameter | 0 | 0 | 14 | 10 | 28 | 64 |
| Through another expression, or with no callee in the tree | 2 | 0 | 64 | 93 | 2 | 71 |

The other calls through a field or a variable find no stored function. On
hiredis these make 12 of 72: the user of the library brings those callbacks.
In the last row, the 64 calls of finit need headers that the clone lacks, and
most name their function in the text.

### Macros that expand into declarations

A macro such as `LIST_HEAD(queue, item)` or `DEFINE_GETTER(size)` may write a
whole function or type. Clang reports the result as a normal declaration at
the place of the macro's use.

1. It makes a symbol like every other. Its location names the line of the
   macro's use, and its `signature` shows what the macro wrote.
2. `annotations` holds the macro's use as written, `DEFINE_GETTER(size)`, so a
   reader knows why the name does not appear in the file.
3. Constants that an `#include "codes.def"` writes into an enum (X-macros)
   belong to the enum, and their location names the line in `codes.def`.

## Tests

A test file matches the request's `tests` globs, or the default ones. Test
code makes no symbols and no edges. The adapter reads four styles:

| Style | A test | Documentation |
| --- | --- | --- |
| Unity | A function whose name starts with `test` or `spec` in a file that includes `unity.h`, or one that `RUN_TEST` names; `TEST(group, name)` of `unity_fixture.h` | [Helper scripts guide](https://github.com/ThrowTheSwitch/Unity/blob/master/docs/UnityHelperScriptsGuide.md), [getting started](https://github.com/ThrowTheSwitch/Unity/blob/master/docs/UnityGettingStartedGuide.md) |
| CMocka | A function that a `cmocka_unit_test…` macro names, or a value of type `CMUnitTest` | [CMocka API, running tests](https://api.cmocka.org/group__cmocka__exec.html) |
| Check | `START_TEST(name)` | [Check manual, chapter 3](https://libcheck.github.io/check/doc/check_html/check_3.html) |
| A plain test program | See below | [CTest](https://cmake.org/cmake/help/latest/command/add_test.html) and [Automake](https://www.gnu.org/software/automake/manual/html_node/Scripts_002dbased-Testsuites.html): exit status 0 passes |

1. **A plain test program** has a `main` in a test file, and none of the three
   frameworks. Each function of that file which `main` reaches, and whose name
   starts with `test` or ends in `_test` or `_tests`, makes one test. When no
   function fits, the program itself makes one test, with the file's name.
   This covers programs that use `assert`, and those with macros of their own,
   as hiredis.
2. **Helpers count.** A test uses what its function calls, and what each helper
   in the test files calls, however deep. On hiredis, `test.c` gives 15 tests.
   They use 75 symbols by themselves, and 103 with their helpers.
3. A call through a pointer inside a test follows the stores of the project,
   too.
4. The adapter carries stand-in headers for `unity.h`, `unity_fixture.h`,
   `cmocka.h` and `check.h`, invented for this project and searched last, as
   for the C++ frameworks.
5. A mapped file that merely holds a function `test_mode()` adds no test. A
   test file without a `main` and without a framework adds none either.

## Entry points

`c-main` lists each `main` of a C file, one entry for each program.

1. It takes the forms of N3220, section 5.1.2.3.2: `int main(void)` and
   `int main(int argc, char *argv[])`. It also takes `int main()`, a third
   parameter `envp`, `void main`, and the K&R form.
2. On Windows, programs start in
   [`wmain`](https://learn.microsoft.com/en-us/cpp/c-language/using-wmain),
   [`WinMain`](https://learn.microsoft.com/en-us/windows/win32/learnwin32/winmain--the-application-entry-point)
   or `wWinMain`.
3. A program takes its name from its file or folder, by the rule of
   `cpp-main`.
4. `cpp-main` lists the C++ files alone, and `c-main` the C files alone. A
   config for a mixed project names both.
5. **Both plugins share one set of taken IDs**, because all IDs of a map
   differ (`docs/schema.md`, section 3). `cpp-main` runs first, whatever the
   order in the config, so a C++ program keeps the plain ID. A C program of
   the same name takes the suffix `@<file>:<line>`. For `app/lend.cc` and
   `tools/lend.c`, each with its `main` on line 1, the map shows `cli:lend` for
   the C++ program and `cli:lend@tools/lend.c:1` for the C one. The same holds
   for `app/main.cc` and `src/main.c`, which both take the project's name.
   Links and tour steps to a C++ program thus keep their target when C joins
   the map. Within one language, the first in file and line order keeps the
   plain ID, as today.
6. A `static` function, a field or a macro named `main` adds nothing. When a
   macro writes `main`, the entry names the line of its use. Two `main`
   functions in one file, under `#if` and `#else`, give the one that the flags
   select.

Later plugins could cover Linux's `module_init`, and command tables. The
stores already lead a table's call to its commands.

## Safety

The code under analysis may come from anyone.

1. libclang parses and never runs code. The adapter starts no compiler, no
   `make`, no `configure` and no program of the project, and makes no network
   call.
2. The allow-list of flags stays: no flag can load a plugin, read a
   precompiled header or write a file. The value of `-x` in a compile command
   only picks one of two languages.
3. Only the environment variable `ACU_LIBCLANG` names the library. Python runs
   with `-P`, so no file of the project can replace a module.
4. The compiler's name in a compile command serves as text. The adapter never
   looks for that program, nor runs it.
5. `include`, `exclude` and the root bound the files that the map shows. The
   adapter follows no link.

## Notes

Each run reports these for C, with a number, when they apply:

1. Units with parse errors, with the first error and its place.
2. Calls that resolved, that left the project, and that made no edge, split by
   reason: a parameter, a pointer without a stored function, no callee.
3. Calls through a pointer that made `heuristic` edges.
4. Functions that only a table names.
5. Lines that the preprocessor removed in every unit that read them.
   `clang_getAllSkippedRanges` lists them.
6. Uses of macros with parameters at file scope.
7. Members of an unnamed `struct` in a variable.
8. Headers that both languages read.
9. External names that several files define.

## Fixture, corpus and build

1. **Fixtures.** `testdata/c/` holds an invented lending library in C, with
   every feature above. `testdata/mixed/` holds a small project in C and C++
   with a shared header. WP-29 adds `testdata/c-tests/`, and WP-30
   `testdata/c-main/`. A test of WP-30 also maps a mixed project with two
   programs of one name, and checks that all IDs differ. `examples/lending-c`
   maps the first fixture through `acu`.
2. **Corpus: `corpus/c/hiredis`**, tag `v1.5.1`, commit `644e399` (19 November
   2026), BSD-3-Clause, 77 files in 944 KB. The project stays, because it
   holds what this design must prove:
   - Tables of callbacks, with up to nine functions behind one call.
   - `#include "dict.c"`, opaque types and declarations by hand.
   - A program in C++ beside the C code, with `.h` files in C++.
   - Fourteen programs with a `main` each, and tests without a framework.

   Three others lost. cJSON holds one library file, and its pointers reach
   only `malloc` and its kind. jansson needs a header that `configure` writes.
   libuv takes over a minute, and one configuration shows one system of three.
3. **The example's options**: `includeDirs: ["."]`, since hiredis brings no
   `compile_commands.json`; `defines: [HIREDIS_TEST_ASYNC]`, which brings back
   459 lines of `test.c`; and, until WP-31, `experimentalC: true`. The default
   globs find `test.c`.
4. **Pins, image and workflow** stay. The workflow's path filters gain
   `examples/hiredis/**`, `examples/lending-c/**` and `corpus/c/**`.
5. **Release.** WP-23 (#86) puts the Clang adapter into the release, so C needs
   no release step.

## Limits

1. The map shows one configuration. Other branches of `#if` stay out, and the
   notes count their lines.
2. A header that the build writes may lack, and Clang then guesses. A type that
   Clang does not know also hides the initializers behind it.
3. A call through a pointer names every function that some object of the type
   may hold, also those that this call never meets.
4. A callback that arrives through a parameter gives no edge at the call. The
   place that passes the function has a `heuristic` edge to it.
5. A function pointer that passes through a `void *`, `dlsym` or `memcpy` gets
   lost. The call then makes no edge, and a note counts it.
6. The function that `__attribute__((cleanup(f)))` or `constructor` runs has no
   call in the source, and libclang does not show the first one's target.
7. Assembly files, and names inside `asm`, make no edges.
8. When two source files define one function for two systems, both appear, and
   a call points at the one that its unit reads.
9. An ID holds the file's path, so moving a file renames its symbols. So does
   adding a `typedef` with a tag's own name.
10. The first mapped C file that reads a header of C++ code changes the IDs of
    that header from `cpp:` to `c:`.
11. The tags of kernel-doc (`@name:`, `Return:`) stay in the text. The
    [kernel's guide](https://docs.kernel.org/doc-guide/kernel-doc.html)
    defines them, and finit holds 96 such lines; a later change can read them.
12. CMocka's setup and teardown functions add no use to a test.
13. A C++ program that joins a map takes the plain entry point ID from a C
    program of its name.
14. Objective-C, CUDA and OpenCL stay out.

## Risks

1. **C++ facts could move.** Both languages share `walk.py` and `extract.py`.
   Each step compares the C++ golden file and the counts of `fmt`.
2. **IDs of mixed projects change once.** A map that skipped `.c` files gains
   them, and its shared headers change from `cpp:` to `c:`. WP-31 says so in
   `docs/adapters/clang.md`.
3. **Large projects take minutes.** Clang parses one unit after another. Redis
   takes 50 seconds for 138 units.
4. **`heuristic` edges could mislead.** On hiredis, the author of WP-28 checks
   30 edges by hand, and at least 10 of them go through a pointer.
5. **The viewer names the adapter twice.** Its help says "clang, clang" for a
   mixed project, one for each entry. The text stays true, and the viewer
   belongs to another work package.

## Answers to the open questions

1. **Macros that expand into functions or types.** They make normal symbols at
   the line of the macro's use, with an annotation that names the macro. See
   "Macros that expand into declarations".
2. **Conditional compilation.** The map shows the configuration that the flags
   select, and a note counts the lines that no unit read: 1,641 of 17,630 on
   hiredis, and 1,182 with the example's define. Another entry in `defines`
   shows another configuration. Joining several configurations into one map
   would mix functions that never run together.
3. **The corpus project.** hiredis 1.5.1, for the reasons above.

## Corrections to the proposal

1. The proposal's ID, `c:<folder>/<file>#<name>`, keeps its form but drops the
   file's extension. A `struct` without a `typedef` keeps its keyword.
2. The proposal draws the `heuristic` edge from the table of callbacks. The
   schema allows `calls` from a function alone. So the edge runs from the
   function that calls through the field, and the stores name its targets. They
   resolve 55 of 74 such calls on hiredis.
3. The proposal counts plain block comments alone. Runs of `//` count too.
4. The schema has no container kind "project", and names the type edges
   `param_type`, `return_type` and `field_type`.
5. Clang's own identifiers (USRs) join declarations, and never serve as IDs.
