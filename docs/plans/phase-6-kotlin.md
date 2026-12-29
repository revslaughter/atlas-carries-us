# Plan: phase 6, the Kotlin adapter

This plan turns issue #27 (WP-20) into work: it records the design of the
Kotlin adapter before the code. WP-32 to WP-41 (#140 to #149) build it. Read
`AGENTS.md`, `docs/schema.md`, `docs/adapters.md`,
`docs/plans/adapter-issues.md` and `docs/plans/phase-6-java.md` first.

It starts from the draft record on PR #83. This work package checked each
claim of that draft again: against the current releases, the public
documentation, and probes on real projects. "Changes from the draft" names
every change. Each number below comes from a run of 29 December 2026.

## Decisions

1. **The Kotlin Analysis API reads the code, in standalone mode.** It gives
   the K2 compiler's view: each declaration as a symbol, each call resolved,
   the supertypes and the overridden members. One Maven artifact holds it:
   `org.jetbrains.kotlin:kotlin-analysis-api`, version **2.5.0**, licence
   Apache 2.0. Dokka, KSP and Android Lint build on the same API. The
   options that this record rejects:

   | Rejected | Reason |
   | --- | --- |
   | The K1 frontend (`BindingContext`, `TopDownAnalyzerFacadeForJVM`) | Kotlin 2.4 dropped language version 1.9, and K1 support with it. |
   | The K2 tree (FIR) through `kotlin-compiler-embeddable` | It has no stable API and no resolution queries. |
   | KSP | Its API is stable, but shows no function bodies, so it gives no calls. It runs inside a build. |
   | A parser alone (PSI, tree-sitter) | It gives names only. Every edge would count as `heuristic`. |
   | Compiled classes | They need a build of the project. |

2. **How stable the API stays.** JetBrains calls the API behind `analyze { }`
   stable. It marks the session setup and the resolution calls
   (`tryResolveSymbols`) as experimental. Stable endpoints move as well: 2.5.0
   refuses to compile the old import of `expressionType`. So the adapter pins
   the exact version, keeps the session setup in `Session.kt` and the
   resolution calls in `Resolve.kt`, and the golden files catch a change of
   behaviour.
3. **Two JVM adapters, not one** (open question 1). The Java adapter needs
   the JDK alone. The Kotlin adapter needs 89 MB of jars. The two readers
   share no type, so one adapter would join them in name only. A mixed
   project names both adapters on the same root in `atlas.yaml`.
4. **The toolchain.** Temurin 25.0.5 (the current LTS) and Maven 3.9.16 come
   from the images, and the digests, that `adapters/java/Dockerfile` names.
   `adapters/kotlin/pins` checks that the two files agree. One property in
   `pom.xml`, `kotlin.version`, names Kotlin 2.5.0 for the compiler and for
   the API. The classes target JVM 25.
5. **The build.** Maven writes `target/acu-adapter-kotlin.jar` and copies the
   libraries to `target/lib/`. The jar's manifest names them, so `java -jar`
   starts the adapter. The `kotlin-stdlib` jar of that folder also serves the
   code under analysis: `listOf` resolves without a class path.
6. **Dependencies.** At run time: `kotlin-analysis-api` and `kotlin-stdlib`,
   both 2.5.0. For tests: JUnit 6.1.3 and
   `com.networknt:json-schema-validator` 3.0.8, as in the Java adapter.
   Everything else that `target/lib/` holds arrives through the API. JSON
   reading and writing stays in the adapter's own code.
7. **The doc format: `markdown`.** KDoc holds Markdown with block tags. The
   schema has no `kdoc` value, and this work changes no contract. The block
   tags fill the doc's fields, so a reader loses nothing.
8. **The language level: 2.5**, the level of the API. Older code reads at the
   same level. Experimental language features stay off.

## The trial run

The corpus project stays `square/moshi`, at commit
`fda59acd68a0fc884c16f659fcaa899d67d3e7ec` (10 December 2026, Apache 2.0). It
mixes Kotlin and Java, keeps Kotlin files in `src/main/java`, and splits one
package over three projects. It holds no `expect` declaration and no web
route, and its only `main` functions sit in `examples/`. "Other real code"
covers those.

The trial used the draft adapter of PR #83, built with the pinned images. Its
request maps `moshi`, `moshi-adapters` and `moshi-kotlin`, without
`moshi/src/main/java16`, and without a class path:

```sh
java -jar adapters/kotlin/target/acu-adapter-kotlin.jar < moshi.json > out.json
```

| Run (4 cores, 16 GB, other work on the machine) | Time | Peak memory |
| --- | --- | --- |
| JDK 25.0.5, no heap limit, four runs | 25.3 to 28.9 s | 533 to 568 MiB |
| The same with `-Xmx512m` | 27.9 s | 509 MiB |
| The same with `-Xmx256m` | 33.1 s | 492 MiB |
| JDK 25.0.5, in a container with 1 GiB and 2 CPUs | 21 s | under 1 GiB |

Each run gave 53 containers, 922 symbols and 1,238 edges. The outputs
differed in the time stamp alone.

**The limits for Moshi: 120 seconds and 1 GiB.** `adapters/kotlin/check.sh`
runs the map of Moshi under `timeout 120`, and sets `-Xmx512m` for the
adapter through `JAVA_TOOL_OPTIONS`.

A probe read all of Okio (341 Kotlin and Java files) in 51 seconds with a
peak of 1,027 MiB. So a larger project needs more than 1 GiB, and gets it: the
adapter sets no limit of its own.

### Other real code

These public projects join no submodule. The author of the step clones each
one to a scratch folder, runs the adapter, and reports the result in the pull
request.

| Project, commit | Proves | Step |
| --- | --- | --- |
| `square/okio`, `0ad572b` | `expect` and `actual`, source sets | symbols, types, calls |
| `ktorio/ktor-samples`, `2725b11` | one name in several projects; `kotlin-main`, `ktor` | calls; 7 |
| `spring-petclinic/spring-petclinic-kotlin`, `a2a8457` | `spring-mvc` | 7 |

## What the adapter reads

1. **Projects.** Each `build.gradle.kts`, `build.gradle` and `pom.xml` under
   the root makes a project. Where one folder holds both kinds, the Gradle
   file wins. Without a build file, the root makes one project.
2. **Names.** A Gradle project takes `rootProject.name` from the settings file
   beside it, else its folder's name. A `pom.xml` gives `artifactId`. The root
   without a build file takes its folder's name. The adapter reads all of
   them as text; the `pom.xml` parser refuses a document type and resolves no
   outside entity.
3. **Files.** Every `.kt` file under a project's folder, outside folders named
   `build`, `target`, `out` or `node_modules`, and outside folders that start
   with a dot. A file belongs to the nearest project above it. The request's
   `include` and `exclude` globs apply. Scripts (`.kts`) stay out, and a note
   counts those outside the build files.
4. **Java files** under the same folders join the session for resolution only.
   They never reach the map.
5. **Source sets.** The path gives the set: `src/<set>/…`. A file without such
   a folder belongs to `main`.
6. **Test files.** The set decides: `test`, any set whose name starts with
   `test` or `androidTest`, and any set whose name ends in `Test`
   ([Android layout][kmp-android]). Outside a `src/<set>/` folder, a name that
   ends in `Test.kt` or `Tests.kt` decides. So `src/main/kotlin/SpeedTest.kt`
   stays on the map. `tests` globs in the request replace this rule. The map
   holds no declaration of a test file.
7. **Options.** `sourceRoots`, `sourcepath`, `classpath` and `classpathFile`
   mean what they mean in the Java adapter. `jdkHome` names the JDK whose
   classes the code sees; by default, the one that runs the adapter.

### Modules of the session

The guide of the API asks for one module for each source set, linked by
`dependsOn`. The draft put all files into one module and left other platforms
out. A probe compared both on the main sets of Okio's project `okio`:

| | One module | One module for each set |
| --- | --- | --- |
| Calls that lose a name of the project, same files | 220 | 39 |
| `actual` declarations linked to their `expect` | 0 of 819 | 929 of 1,013 |
| Files read | 118 | 147 |

So the session gets one module for each **layer**:

1. `commonMain` makes a layer.
2. The JVM layer holds `main`, `jvmMain`, and every set of a project without a
   `commonMain` (build types and flavours included). `androidMain` joins it,
   except in a project that also has a `jvmMain`: there it makes its own.
3. Each other set of a project with a `commonMain` makes a layer, JavaScript,
   Wasm and native sets included.
4. A layer holds the files of every project that has the set. Projects then
   resolve each other's names without a read of their build scripts. "One name
   in several projects" below covers the cost.
5. The parent of a layer comes from Kotlin's
   [default hierarchy][kmp-hierarchy], by name: `iosArm64Main` → `iosMain` →
   `appleMain` → `nativeMain` → `commonMain`, over the sets that exist. Any
   other set depends on `commonMain`.
6. Test sets make layers the same way, with their main layers as friends.
7. Every layer uses the JVM platform and turns `MultiPlatformProjects` on. With
   the common platform and the JVM's `kotlin-stdlib` jar, calls in `commonMain`
   lost 122 names of the project; with the JVM platform, none.

Names from platform libraries (`platform.posix`, `kotlinx.cinterop`) stay
unresolved and join the note of unresolved names.

### One name in several projects

A layer joins all projects, also those that no build joins. So two of them may
declare one name. A module for each project would need the dependencies that
only the build scripts name, and the API refuses modules that depend on each
other in a circle. Probes showed what the session answers:

- For a class, object or alias, it gives the declaration of one project to every
  user. A Kotlin class even hides the Java class of the user's own project.
- For a top-level function with the same parameter types, or a top-level
  property, it reports a failure, with one candidate from each project.
- Two source sets of one project (`debug` and `release`) behave the same way.
- Between two layers, it takes the nearer one and reports success. A project
  declares `User` in `commonMain`, and another declares `User` in `main`. Then
  the first project's `jvmMain` gets the second project's `User`.
- Among overloads, it takes the most specific one and reports success. The
  user's project declares `show(x: Any)`, and another project `show(x: String)`.
  Then `show("s")` gives the second.

So the adapter checks each target before it uses it. The rules need two terms:

- **A name** means a package and the simple name of a top-level declaration,
  without its kind, receiver and parameter types. A member has the name of the
  top-level class around it. `class Job`, its members, `fun Job(x: Any)` and
  `fun Book.Job()` share one name. Java files count too.
- **A file sees** its own layer and the parents of that layer. A test file also
  sees the main layers.

1. **Where to look.** The adapter looks for the target's name in the layers that
   the user's file sees. It takes the first of these places that declares it:
   - **own**, in the user's project: the user's source set, `main`, the set that
     a test set tests (`jvmMain` for `jvmTest`, `debug` for `testDebug`), and
     the parent layers of these;
   - **variant**: the other source sets of the user's project, such as `debug`;
   - **other**: the other projects.
2. **A target in that place** stays. In the place "variant", only one source set
   may declare the name. In the place "other", only one project may, and only
   one of its variants. The `expect` and `actual` pair of one project never
   counts as two.
3. **A target outside that place** gives way to the declaration there with the
   same kind, path and parameter types, in the nearest layer. When the parameter
   types of a class's member differ, the only member with that path counts, and
   the edge counts as `heuristic`. For an alias, the adapter then reads the
   class that the right alias names. The `expect` of an `actual` comes from the
   parent layers alone.
4. **No right target.** The use makes no edge, and a note counts it. Examples:
   - a third project that uses the name;
   - code in `main` that uses a class of both `debug` and `release`;
   - a member that the user's own class inherits;
   - an overload in another project, such as `show("s")` above. An extension on
     another receiver, and a function beside a constructor, count the same way.
     Only the build scripts tell whether the user's project depends on the other
     one.
5. **A star import.** Kotlin prefers a name of the file's own package to one
   from `import t.*`. So another project's `Shape` in that package hides the
   user's own `t.Shape`. A target in the place "other" makes no edge, and the
   same note counts it, when the user's project declares its simple name in a
   package that the file imports with `*`. A target stays when an import or the
   use itself spells its package.
6. **A type from the wrong declaration.** In `user.address().zip()`, the session
   takes the type of `address()` from the `User` that it chose, so `zip` may sit
   in a class that only the other project has. Two rules stop such an edge, and
   the note of rule 4 counts it:
   - No edge joins two projects that share a class, object or alias in the
     layers that the user's file sees. One class path holds one class of a name,
     so neither project should depend on the other. A class in the other
     project's tests stops only edges into those tests: `moshi-kotlin-tests` and
     `moshi-kotlin` both hold a `KotlinJsonAdapterTest`, and the first one tests
     the second.
   - In a file where rule 4 or 5 applies to a name, a call with a receiver makes
     no edge to another project that declares this name.
7. The rules cover every target: an edge, a `refs` entry, a `sym:` link, the
   `expect` of an `actual`, a symbol that a test uses, a route function, a
   handler, and a property whose value a plugin reads.

A probe ran rules 1 to 6 on an invented fixture that holds each form above. Each
use of a shared name got the declaration of its own project, or no edge.

A second probe compared the rules with one session for each project, on
`ktor-samples` with its tests: 36 projects that share 9 names. Each project's
own session gave 717 calls and callable references a target. Without the rules,
3 of them pointed at another project, and 10 gave no edge. With the rules, none
points at another project, and 3 give no edge. Those 3 call methods that the
other project's class lacks, so they join the note of calls without a candidate.

The comparison by name costs little. With their tests, Moshi shares one name,
and Okio shares two: `FileSink` and `FileSource`, in `commonMain`, `nativeMain`
and `wasmWasiMain` of three projects. The rules took no edge between projects
from either one.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A Gradle or Maven project, or the root | `kt:mod:<name>` | `module`, "Gradle project", "Maven project" or "project" |
| A package: the unit | `kt:pkg:<package>` | `package`, "package" |
| A file | `kt:file:<path>` | `file`, "file" |

1. The tree runs project → package → file. Packages stay flat. A source set
   makes no container, because `commonMain` and `jvmMain` share their packages.
2. A package that several projects share takes the project of its first file,
   by path. A note names each such package.
3. The default package takes `kt:pkg:(default)`. Two projects with one name:
   the second and later gain `@<path>`.

### Symbol IDs

`kt:<package>#<path>`. The path joins the enclosing declarations with dots,
without backticks. A companion object keeps its name, `Companion` by default.

| Case | ID |
| --- | --- |
| A member | `kt:org.example.lending#Library.borrow` |
| A nested type; a companion's member | `…#Library.Shelf`; `…#Library.Companion.open` |
| Overloads: `find(id: BookId)`, `find(title: String, vararg tags: Tag)` | `…#Library.find(BookId)`, `…#Library.find(String,vararg Tag)` |
| Top-level items of `Books.kt` and `Loans.kt` in one package | `…#label` and `…#dueDate`: the file plays no part |
| An extension: `fun Book.label()`, `val Book?.age` | `…#Book.label`, `…#Book.age` |
| An extension on a companion: `fun Library.Companion.demo()` | `…#Library.Companion.demo` |
| A constructor; two constructors | `…#Loan.<init>`; `…#Loan.<init>(Book)`, `…#Loan.<init>(Book,Int)` |
| A property `size` beside `fun size()` | `…#Shelf.size`, `…#Shelf.size()` |
| A class `Job` beside `fun Job()` | `…#Job`, `…#Job()` |
| A member of an enum entry | `…#Op.PLUS.apply` |
| `expect fun now(): Long` in `commonMain` | `…#now` |
| Its `actual` in `src/jvmMain/kotlin/Clock.kt` | `kt:org.example.lending/src/jvmMain/kotlin/Clock#now` |

1. **The parameter list** joins the path of a function or constructor when any
   other declaration with the same ID prefix has the same path. A property or
   a class never takes one.
2. **A parameter** gives its type as written, without spaces, comments,
   annotations, type arguments and the names inside a function type. `?`
   stays. `(Foo<A>) -> Bar<B>` gives `(Foo)->Bar`. The adapter removes type
   arguments by nesting depth. The context parameters come first, each with
   `context`: `info(context Log,String)`.
3. **An extension** starts with its receiver's class path, without package,
   type arguments and `?`. A receiver that does not resolve gives its type as
   written. The symbol's `parent` stays the file, or the class around it.
4. **An `actual` declaration** names its file in place of the package alone,
   as section 3 rule 3 of the schema allows and the TypeScript adapter does.
   The members of an `actual` class follow. Such an ID survives an edit above
   the declaration. The draft's `@<file>:<line>` does not, and Okio alone has
   1,034 `actual` declarations.
5. **Any other clash** (build variants, private functions of two files): the
   second and later, by path and line, gain `@<file>:<line>`.

A probe tested the parameter list. Of the 27 shared paths in Moshi, one clash
remained: two `main` functions of its samples. Of the 398 in Okio's
`commonMain` and `jvmMain`, none remained beside the `expect` and `actual`
pairs, which rule 4 keeps apart.

## Symbols

| Kotlin | `kind` | `languageKind` |
| --- | --- | --- |
| `class`, and `data`, `value`, `sealed`, `annotation` classes | `class` | "class", "data class", "value class", "sealed class", "annotation class" |
| `object`, `data object`, `companion object` | `class` | the same words |
| `enum class`; an enum entry | `enum`; `constant` | "enum class"; "enum entry" |
| `interface`, `fun interface`, `sealed interface` | `interface` | the same words |
| `typealias`, also nested | `type_alias` | "typealias", with `type` |
| A function, top-level; in a type | `function`; `method` | "function" or "extension function" |
| A property; a `val` or `var` of a primary constructor | `property` | "property" or "extension property" |
| `const val` | `constant` | "constant", with `value` |
| A primary; a secondary constructor | `constructor` | "primary constructor"; "constructor" |
| The constructor that Kotlin adds to a class without one | `constructor` | "implicit constructor" |

1. **The implicit constructor** makes a symbol, at the class's line, for each
   class that is no interface, object, enum, annotation or `expect` class. In
   Moshi, 61 of 208 uses of a constructor reach one. Without the symbol, those
   calls would have no target, and the class's `init` blocks no owner.
2. **Members of an enum entry's body** make symbols below the entry.
3. `modifiers` hold the words as written, in the order of Kotlin's style
   guide, and `var` for a property that may change.
4. `annotations` hold the annotations as written, each use-site target
   (`@file:`, `@get:`, `@all:`) included.
5. `exported`: `public`, `internal`, or `protected` in an `open`, `abstract` or
   `sealed` class, with every enclosing type exported. `internal` code serves
   every package of its module, so it crosses the unit. An interface's member
   counts as `public`, an enum entry as its class, an `override` without a
   word as the member that it overrides.
6. `signature`: each parameter's type as written, with `refs`; `optional` and
   `default`; `rest` for `vararg`. Context parameters come first, then the
   receiver as a parameter named `this`. `results` holds the declared type, or
   the inferred one. `text` holds the declaration without its annotations, doc
   and body.
7. `type` holds a property's or alias's type. An explicit backing field
   (`field: MutableList<Book>`) stays in `signature.text`.
8. `satisfies` lists the supertypes outside the map, as written, except `Any`
   and `Enum`.
9. Local functions and classes, lambdas, anonymous objects and other generated
   members (`copy`, `componentN`, `entries`) make no symbol.
10. A file that the adapter cannot read, or that has a syntax error, adds a
    note. The run goes on.

## Docs

The rules follow [Document Kotlin code: KDoc][kdoc].

1. The body becomes blocks: paragraphs, lists, fenced and indented code,
   headings, quotes; inline: code, links, emphasis, strong text. The summary
   holds the first sentence of the first paragraph.
2. `[Book]`, `[Book.title]` and `[the book][Book]` resolve through the session.
   A target on the map becomes a `sym:` link, any other target code. KDoc has
   no syntax for one overload of several: the link takes the first, by path
   and line. A web link stays a link.
3. The tags:

   | Tag | Goes to |
   | --- | --- |
   | `@param name`, `@param[name]` | `params`, or `typeParams` for a type parameter |
   | `@receiver` | `params`, under `this` |
   | `@return` | `returns` |
   | `@throws`, `@exception` | `throws` |
   | `@see` | `seeAlso` |
   | `@since` | `since` |
   | `@sample` | `examples`, with the function's body when the session holds it, else its name |
   | `@constructor` | the doc of the primary or implicit constructor |
   | `@property name` | the doc of that property, when it has none of its own |
   | `@author`, `@suppress`, any other | `tags`, text kept |

4. A class's `@param` for a value parameter goes to its primary constructor.
5. KDoc has no `@deprecated` tag. The annotation `@Deprecated` fills
   `deprecated` with its message, or its text as written when the message is
   not a constant.
6. A member without a doc that overrides one of the map takes that one's doc.
   An `actual` declaration without a doc takes its `expect` declaration's.
7. A file takes the first comment above its package clause, its imports and
   its first declaration, in the format `plain`. A licence header and the KDoc
   of the first declaration stay out.
8. A package has no doc comment in Kotlin. [Dokka's Markdown
   files][dokka-packages] stay unread; the limits say so.
9. A link in a doc makes no edge.

## Edges

Every edge points from the user to the thing used. A probe confirmed that
the API resolves each construct below.

**Confidence.** An edge counts as `exact` when the API reports success. It also
counts as `exact` when the API reports several candidates for one shared name,
and "One name in several projects" leaves one of them. It counts as `heuristic`
in two cases:

1. The API reports a failure with exactly one candidate, and the call has no
   receiver or a receiver with a known type.
2. "One name in several projects" finds a member by its path alone.

These calls make no edge, and a note counts them:

1. a call with no candidate, or with several that the rules do not settle;
2. a failed call with a receiver of unknown type: its one candidate named the
   wrong function in several samples from Okio;
3. a failed call without a receiver, when those rules leave its one candidate in
   another project, or when it extends a type that resolves. In `ktor-samples`,
   three calls of Ktor's `get` matched a private `Random.get`, two of them in
   another project. An extension of an unresolved type, such as `Route.login()`,
   keeps its `heuristic` edge.

### Calls and property code

`from` names the function, constructor, property or enum entry around the use,
and `to` the symbol that runs. Each row counts as `exact`, or as `heuristic` by
the rule above.

| Construct | Edge | Other common forms |
| --- | --- | --- |
| A function call | `calls` | `a.f()`, `a?.f()`, infix `a to b`, a call with a trailing lambda, a generic call, `super.f()`, a default argument's code, a call inside a string template |
| An extension call | `calls`, to the extension | through a nullable receiver, inside `with` or `run`, on a companion, with a context parameter |
| A constructor call | `calls`, to the constructor, written or implicit | `Outer().Inner()`, through a `typealias` (to the class's constructor), `this(…)`, `super(…)`, `: Base(x)`, an anonymous object's `: Base(x)`, an enum entry's `A(1)` |
| A callable reference | `calls` | `::save`, `Book::label`, `book::label`, `::Book`; `Book::title` by the rule for properties |
| An operator | `calls`, to the operator function | `+ - * / % ..  ..<`, `+a`, `-a`, `!a`, `a++`, `a += b` (`plusAssign`, or `plus`), `a[i]`, `a[i] = b`, `a[i] += b` (`get` and `set`), `in`, `!in`, `in` inside `when`, `<`, `==` with a written `equals`, `a(b)` (`invoke`) |
| A `for` loop | `calls`, to `iterator`, `hasNext` and `next` | an extension `iterator` |
| Destructuring | `calls`, to a written `componentN` | in a lambda's parameter, in a `for` loop. By name, `(val x, val y)` reads the properties: see their row |
| A delegate, `by` | `calls`, to `getValue`, `setValue` and `provideDelegate`, from the property | a local delegated property, an extension `getValue` |
| A read or write of a property that can run code | `calls`, to the property | an accessor with a body, a delegate, an `open`, `abstract`, `override`, `expect` or `actual` property, a property of an interface |
| `copy` of a data class | `calls`, to its primary constructor | named arguments |

1. **Which symbol owns the code.** A function's body and default values: the
   function. An initializer, delegate or accessor: the property. An `init`
   block and the superclass call: the primary or implicit constructor; in a
   class with secondary constructors alone, each one without `this(…)`. A
   lambda, a local function or class, and an anonymous object: the member
   around them.
2. A call through an interface points at the interface's member. A call from
   common code points at the `expect` declaration.
3. A read of a plain property makes no edge: it runs no code. In Moshi, 278 of
   2,277 accesses run code by the rule above.

### Types and packages

| Construct | Edge | Other common forms | Confidence |
| --- | --- | --- | --- |
| A superclass | `extends` | an object, an interface to its superinterface, a supertype through a `typealias` | `exact` |
| An interface of a class | `implements` | an object, an enum, delegation (`: Store by store`) | `exact` |
| An `override` | `overrides`, to the nearest one on each line of supertypes | a property, a `val` parameter with `override`, a member of an enum entry | `exact` |
| An `actual` class, object or alias | `implements`, to the `expect` one | `actual typealias` | `exact` |
| An `actual` function, constructor or property | `overrides`, to the `expect` one | a member of an `actual` class | `exact` |
| A property's type | `field_type` | an inferred type, a `val` parameter | `exact` |
| A parameter's type | `param_type` | the receiver, a context parameter, `vararg` | `exact` |
| A result's type | `return_type` | an inferred type | `exact` |
| A package that a file names | `imports`, package to package | an import of a function, `import a.b.*`, `import … as`, a qualified name in code | `exact` |

1. Each type edge covers type arguments, nullable types, function types,
   bounds of type parameters, and the target of a `typealias` beside the alias.
2. An `actual` callable uses `overrides`, not `implements` as in the draft: the
   viewer continues a trace from a function through `overrides`, so a trace
   reaches the platform's code. `docs/adapters/kotlin.md` explains the word.
3. Outside packages go to `externalImports`. `kotlin`, `kotlin.*`, `java.*`,
   `javax.*`, `jdk.*` and `sun.*` stay out.

### Constructs without an edge

A counted note covers each of these:

1. a call, supertype or type that does not resolve;
2. a call into the project's own Java code (the Java adapter's map holds the
   target, and `acu` refuses an edge to an ID that the map lacks);
3. a call in an `init` block or a superclass call of an `object` or of an
   enum without a written constructor, which have no constructor symbol;
4. a call to a generated member (`valueOf`, `values`, `entries`), or to the
   constructor that a `fun interface` gives (`Action { }`);
5. a call of a function value (`block()`), whose code no name gives;
6. an `actual` declaration whose `expect` one the session does not find;
7. a use that "One name in several projects" leaves without an edge, by its
   rules 4 to 6.

No edge and no note: `Book::class`, `is Book`, `as Book`, the type of a local
variable, and an annotation, which `annotations` shows. The schema has no edge
kind for them.

## Tests

| Framework | A test | Documentation |
| --- | --- | --- |
| JUnit 5 and 6 | `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory`, `@TestTemplate`, in a class or in `@Nested` classes | [JUnit: definitions][junit] |
| JUnit 4 | `org.junit.Test` | [JUnit 4: Test][junit4] |
| `kotlin.test` | `@Test` on a function of a class, in every source set | [kotlin.test: Test][kotlin-test] |
| TestNG | `@Test` on a function, or on a class for each of its public functions | [TestNG: annotations][testng] |
| Kotest 6 | the styles below | [Kotest: testing styles][kotest] |

1. An annotation or superclass counts by its resolved type. Without the
   library, it counts by the file's imports: by name, with `as`, by `*`, or by
   a qualified name in the code. A function or class of the project with the
   same name never counts.
2. **Kotest.** A class that extends a style. Tests sit in the lambda of the
   superclass call or in an `init` block.

   | Style | Containers | Tests |
   | --- | --- | --- |
   | `FunSpec` | `context` | `test` |
   | `ShouldSpec` | `context` | `should` |
   | `DescribeSpec` | `describe`, `context` | `it` |
   | `BehaviorSpec` | `context`, `given`, `and`, `when`, also with a capital | `then`, `Then` |
   | `FeatureSpec` | `feature` | `scenario` |
   | `ExpectSpec` | `context` | `expect` |
   | `WordSpec` | `"…" should { }`, `"…" When { }` | `"…" { }` |
   | `FreeSpec`, `StringSpec` | `"…" - { }` | `"…" { }` |

   A word with the prefix `x` (`xtest`) counts the same way. The page does
   not describe `AnnotationSpec`, so its `@Test` functions add to a note. A
   test whose name is no constant, or that a loop or `withData` makes, adds
   to the note too.
3. **Names.** The classes and the function join with dots:
   `LibraryTest.Borrowing.refusesALentBook`. A Kotest test joins with ` > `:
   `LibrarySpec > borrowing > refuses a lent book`.
4. **Which symbols a test records.** Every symbol of the map that the test's
   body names: a call, a constructor, a type, a property. When the body uses a
   function or property of a test file (a helper, or a member of the test's own
   class), the symbols that this one names count too, at any depth, each
   declaration once. Code that runs before each test (`@BeforeEach`,
   `beforeTest`) does not count: it would link every test to the same symbols.
5. A disabled test still counts.

## Entry-point plugins

`adapters/kotlin/acu-adapter.json` lists `kotlin-main` and `ktor`. The Java
adapter's manifest owns `spring-mvc`, and `cli/build.rs` refuses a second
owner. The Kotlin adapter answers to all three names; a Kotlin project writes
`adapter: kotlin` beside `spring-mvc` in `atlas.yaml`.

A call or annotation counts by its resolved name. When it does not resolve, it
counts by name and import, as in the tests. A call that resolves to a function
outside the framework never counts.

### `kotlin-main`

[Program entry point][kotlin-main] and
[`@JvmName`, `@JvmStatic`][kotlin-jvm] give the rules.

1. A top-level `main` that is not `private`, without receiver and type
   parameters, with the result `Unit`, and with no parameter, one
   `Array<String>`, or `vararg` of `String`. It may carry `suspend`. A file
   with both forms gives one entry, for the form with the parameter.

   The session gives the result, written or inferred:

   | Result | Example | Entry |
   | --- | --- | --- |
   | `Unit` | `fun main() { }`, `fun main() = println()` | yes |
   | Inferred, does not resolve | `fun main() = runBlocking { }`, `= coroutineScope { }`, `= Tool().main(args)`, without a class path | yes, and a note counts it |
   | Written, does not resolve | `fun main(): Code` | no, and the note counts it |
   | Another type | `fun main() = 42` | no |

2. A `main` with `@JvmStatic` in an object or companion object, in the same
   two forms and with the same results.
3. The entry: kind `cli`, named after the JVM class. That class is the file's
   (`LendCtlKt`, or the name in `@file:JvmName`), the object's, or the class
   around the companion.
4. A `main` in a JavaScript or Wasm set adds to a note, because no shell
   starts it. So does a `main` with `@JvmName`.
5. Not an entry: `fun Application.main()`, which `ktor-samples` has seven
   times, a `main` in a class, and a nested or local one.

### `ktor`

[Routing][ktor-routing], [type-safe routing][ktor-resources],
[WebSockets][ktor-websockets] and [server-sent events][ktor-sse] give the
rules. Ktor's source at `5a35a55` confirms the HTTP methods.

1. A block starts at `routing { }` or `install(RoutingRoot) { }`.
2. `route("/x") { }` adds a prefix. `route("/x", HttpMethod.Post) { }` and
   `method(HttpMethod.Post) { }` set the method; their `handle { }` makes the
   entry. A `handle { }` without a method around it answers every method, and
   gives `ANY`. The method folds from these forms, with or without a class path:

   - a constant of `HttpMethod`: `HttpMethod.Post`, or `Post` by an import from
     the companion;
   - `HttpMethod("CUSTOM")` and `HttpMethod.parse("CUSTOM")`, when the argument
     folds to a constant; the text stays as written;
   - a `val` that holds one of these or another such `val`: top-level, in an
     object, or local, in any file or project. A `val` with an accessor or a
     delegate, or one that a subclass may override, does not fold.

   `ktor-samples` declares `val CUSTOM_METHOD = HttpMethod("CUSTOM")` in one
   project and calls `method(CUSTOM_METHOD) { }` in another. A probe read the
   value `CUSTOM` there without a class path.
3. `get`, `post`, `put`, `delete`, `patch`, `head`, `options` and `query`, with
   a path or without one, make an entry.
4. `get<Articles.Id> { }` takes its path from `@Resource` on the class and on
   the class of its parent property.
5. `webSocket`, `webSocketRaw` and `sse` make a `GET` entry.
6. A `Regex("…")` path shows as written: `GET /files/Regex(.+)`.
7. Any other call with a lambda inside a block (`authenticate`, `rateLimit`,
   `header`) adds no path; the routes in it count.
8. A function on `Route` or `Routing` holds routes. A call to it inside a
   block carries the prefix into it, across files, once for each call. A
   function on `Application` starts at `/`. A function on `Route` that no
   block calls starts at `/`, and a note counts it.
9. A path keeps its trailing slash, because Ktor tells `/x` and `/x/` apart.
   A constant or a template of constants folds.
10. The handler: for a lambda, the function that registers the route, with
    `inline: true`; for a reference (`get("/x", ::list)`), that function.
11. A note counts: a path that holds no constant, or a method that does not
    fold (a parameter, a `var`, a getter), each with the routes below it; a
    route in a loop, such as `for (m in ALL_METHODS) method(m) { }`; static
    content (`staticResources` and its kin). None of these makes an entry.
12. A call on any other receiver (`client.get("…")`, `map.get(key)`) makes no
    entry.

### `spring-mvc`

[Mapping requests][spring-mvc] gives the rules. They match the Java adapter's.

1. A class with `@Controller` or `@RestController`. Its `@RequestMapping`
   gives one prefix or several.
2. A function with `@GetMapping`, `@PostMapping`, `@PutMapping`,
   `@DeleteMapping` or `@PatchMapping`; or with `@RequestMapping`, once for
   each `method`, else `ANY`.
3. Paths come from the positional arguments, `value` or `path`: a string,
   several strings, `[…]`, `arrayOf(…)`, a `const val`, or a template of
   constants. `method` takes `[RequestMethod.GET]` and `arrayOf(…)`. A path
   without a leading slash gains one, as in `@GetMapping("vets.json")`.
4. `${…}` stays as written: Spring resolves it at start.
5. A note counts: a path that holds no constant, a mapping on a function of an
   interface that a controller implements, `@HttpExchange` in a controller,
   and an annotation of the project that carries `@RequestMapping`.

**Android components: not now.** The schema has no entry-point kind for a
screen. `@Composable` functions wait too.

## Generated code and Android (open questions 2 and 3)

1. **kapt, KSP and compiler plugins do not run.** Generated classes stay off
   the map: the search skips `build/`. A note counts the annotations that ask
   for a generator: `@Serializable`, `@Parcelize`, `@JsonClass`, Dagger's and
   Hilt's `@Component`, `@Module` and `@HiltAndroidApp`, Room's `@Dao`,
   `@Database` and `@Entity`. A person who wants generated code on the map
   runs the build once and lists the folder in `sourceRoots`.
2. **Compose.** Its compiler changes bodies, not declarations. `@Composable`
   functions and their calls appear as written.
3. **Android resources and `R`.** The adapter reads no resource and no
   `AndroidManifest.xml`. `R.layout.main` stays unresolved and counts in that
   note. With `android.jar` and the generated `R.jar` in `classpath` it
   resolves, and makes no edge: both sit outside the map.

## How the adapter avoids running the code

1. It runs no Gradle, no Maven, no annotation processor and no compiler
   plugin, writes no class file, and makes no network call. The API reads
   source text and jars.
2. `java -jar` uses the jar's own manifest as the class path, so the mapped
   folder never joins it, although `acu` may start the adapter there. The
   entries of `classpath` go to the session as data, never to a class loader.
3. A probe planted in the mapped folder: a class named like the adapter's main
   class, a compiler plugin with its service file (loose, in a jar beside the
   sources, and on `classpath`), eight service files, `idea.properties` and
   `.hotspotrc`. None ran. As a control, the planted main class ran when a
   command named the folder on the class path.
4. WP-32 repeats that probe as a test. `CONTRIBUTING.md` and `docs/adapters.md`
   hold the general rule.

## Notes

The output's notes name, when they apply, each with a count:

1. names that the session could not resolve, and the option `classpath`;
2. calls with one candidate that became `heuristic`, and calls without a
   usable candidate;
3. each entry of "Constructs without an edge";
4. annotations of known generators;
5. packages that several projects share;
6. `actual` declarations and those without an `expect`;
7. files with a syntax error, unreadable files, and scripts left out;
8. tests and entry points that a rule above counts.

## Fixtures

Each step owns `adapters/kotlin/testdata/<step>/` and
`adapters/kotlin/testdata/golden/<step>.json`. The steps: `skeleton`,
`symbols`, `docs`, `types`, `calls`, `tests`, `kotlin-main`, `ktor`,
`spring-mvc`.

1. Each folder tells one part of the invented lending library, in its own
   package `org.example.lending.<step>`, without the dash.
2. `request.json` in the folder holds the options and plugins, so the test
   harness finds a new step without a change to shared code.
3. Stubs of a library sit in `<step>/stubs/`, on the option `sourcepath`. A
   named fact runs the same fixture without that option, to cover the rules by
   import.
4. `examples/lending-kotlin/atlas.yaml` maps all of `adapters/kotlin/testdata`
   without `golden/` and the stubs, with the three plugins and
   `adapter: kotlin` beside `spring-mvc`. It holds a count snapshot.

## Limits

1. Without a class path, edges that depend on a library's types drop out. A
   lambda of an unknown function can hide the type of its receiver.
2. Kotlin code that calls the project's Java code shows no edge, and Java code
   that calls Kotlin shows none either.
3. Members that a generator or compiler plugin adds do not appear.
4. A project with its own source set hierarchy gets the default one. In Okio,
   966 of 1,034 `actual` declarations found their `expect` one; the project's
   real hierarchy gave 1,025.
5. Names of native, JavaScript and Wasm libraries stay unresolved.
6. A second declaration with a function's name adds a parameter list to the
   first one's ID. Links and `atlas.yaml` entries that name it break.
7. Moving an `actual` declaration to another file changes its ID.
8. Reflection, dependency injection and proxies hide what code runs.
9. The viewer keys members by name inside an item, so `Op.PLUS.apply` and
   `Op.apply` share a row there.
10. Kotlin's experimental features resolve in part or not at all: companion
    blocks and extensions (`-Xcompanion-blocks-and-extensions`), and
    collection literals for the project's own types.
11. Packages carry no doc.
12. A layer resolves names across projects that do not depend on each other. A
    name that only one other project declares counts as that one's, although the
    user's project may take it from a library.
13. In a class that several projects declare, a member that only the user's own
    class has resolves to nothing, and joins a note.
14. Rule 6 of "One name in several projects" works file by file. When rule 4 or
    5 stops a use in one file, another file may still get a wrong edge through a
    type that it infers from that use.
15. A call into another project loses its edge when the user's own project
    declares the same name, also when the user's own function cannot take the
    arguments. The note counts the call.

## Risks

1. **The API moves.** An upgrade may break the build. The two files of
   decision 2 hold most of the exposure.
2. **`sun.misc.Unsafe`.** The API's IntelliJ classes use it. JDK 25 and 26
   print one warning to standard error and work. With
   `--sun-misc-unsafe-memory-access=deny`, the adapter fails at start, and
   [JEP 498][jep498] plans that as a later default. The adapter needs a JDK
   25; `acu doctor` checks it. Standard output stays clean.
3. **Size.** 89 MB of jars. Three of them (`jansi`, `lz4-java`, IntelliJ's)
   hold native libraries for several systems, so the release must start the
   adapter on each one.
4. **Licences.** Most jars name Apache 2.0, `checker-qual` MIT, and `stax2-api`
   BSD. The Maven files of `antlr4-runtime`, `guava`, `failureaccess`, `oro`,
   `listenablefuture` and `auto-value-annotations` name none themselves; the
   release step checks them.
5. **Memory.** One session holds a whole run.

## Changes from the draft

These claims of the draft held: the artifact, its version and place on Maven
Central; two adapters; the toolchain and the build; the `markdown` format; the
project and file search; the container table; the manifest's owner of
`spring-mvc`; Android components left out; and the answers on generated code
and `R` classes. The rest changed:

| Topic | Draft | This record |
| --- | --- | --- |
| K1 | "receives no new features" | Kotlin 2.4 ended its support |
| Rejected options | two | KSP, parsers and class files too |
| Trial run | none | command, time, memory and limits |
| Session | one JVM module; other platforms left out | one module for each layer; every platform read |
| A name that several projects declare | one project's declaration, as `exact` | the one of the user's own project, else a counted note |
| Test files | name globs everywhere | the source set decides |
| `sourcepath` | in the code, not in the record | an option |
| Parameter list in an ID | for overloads only | for any clash of a function |
| Type arguments in an ID | a greedy pattern, wrong for function types | removed by nesting depth |
| ID of an `actual` | `@<file>:<line>` | names its file |
| Extension's receiver in an ID | the simple name | the class path |
| Implicit constructors | no symbol, calls dropped in silence | a symbol |
| Members of an enum entry | no symbol | symbols |
| Context parameters, `@all:`, backing fields, nested aliases | absent | covered |
| KDoc | no `@param[name]`; no rule for an overloaded link | both covered |
| Edges | all `exact` | `heuristic` for one candidate, or for a member of a shared class with other parameter types |
| Operators, `for`, destructuring, `provideDelegate`, `invoke`, enum entries, `copy` | three operators only | covered |
| Property accesses | no edge | an edge when code can run |
| `actual` callable to `expect` | `implements` | `overrides` |
| Lost calls | a line in the limits | counted notes |
| Test helpers | the test's body only | followed through test files |
| Kotest | the lambda form | `init` blocks, `x` words, `and`; `AnnotationSpec` noted |
| `kotlin-main` | no mention of `vararg`; any inferred result accepted | `vararg` accepted; the session gives the result; an unresolved one noted; JavaScript and Wasm noted |
| `ktor` | an unknown path became empty; trailing slashes lost; a method read by its last word | counted notes; slashes kept; methods folded, else noted; `ANY`, typed routes, `query`, WebSockets, events and regular expressions added |
| `spring-mvc` | no limits | counted notes for the forms it cannot follow |
| Fixture | one for all steps | one for each step |

## Corrections to the later issues

1. **WP-32 (#140), skeleton.** Split it: the parts of PR #83 that it needs
   already hold about 850 lines of Kotlin, before tests, the image, the
   workflow and the layers of this record.
   - 32a: `pom.xml`, `Dockerfile`, `pins`, workflow, manifest, protocol, JSON,
     messages, plugin stubs, test harness, the safety test.
   - 32b: projects, source sets, layers, containers, `corpus/kotlin/moshi`,
     `examples/moshi/atlas.yaml`, the limits, `docs/adapters/kotlin.md`.

   Add `cli/src/adapter.rs` to the owned files of 32a. Its test asserts that no
   manifest named `kotlin` exists, so the new manifest breaks it; another
   invented name keeps the test's meaning. The manifest lists `kotlin-main` and
   `ktor` only.
2. **WP-33 (#141), symbols.** Add criteria: implicit constructors, members of
   enum entries, context parameters, and each row of the ID table. The ID test
   also runs on Okio from a scratch clone. This step writes the rules of "One name
   in several projects", because `refs` need them first.
3. **WP-34 (#142), docs.** Add `@receiver`, `@exception`, `@since`, `@author`,
   `@suppress`, `@param[name]`, `@Deprecated`, and labelled links.
4. **WP-35 (#143), types and calls.** Split it: "Types and packages" first
   (fixture `types`), then "Calls and property code" (fixture `calls`). Each
   checks 30 random edges of Moshi. The first also checks `expect` and
   `actual` on Okio. Add a criterion to both: a name that several projects
   declare gives an edge to the declaration of the user's own project, or no
   edge and a counted note. Named facts cover it on a fixture with three
   projects, two of which declare one `User`:
   - in one layer: a type, a constructor, a member, a member with other
     parameter types, a member that one `User` inherits, a function, an alias, a
     call on a type from the wrong declaration, a use from the third project,
     and a `debug` and `release` pair;
   - in two layers: one project declares `User` and `greet(Int)` in `commonMain`
     and uses them in `jvmMain`, the other declares both in `main`; and two
     projects that declare the same `expect` and `actual` pair;
   - overloads: `show(x: Any)` in the user's project and `show(x: String)` in
     the other one, the same for an extension on `Any` and on `String`, a
     function beside a constructor, and `debug` beside `release`;
   - a star import, and the same name with an import of its own;
   - tests: `jvmTest` that uses `User` of `commonMain`, `test` and `testDebug`
     that use a class of both `debug` and `release`, and a project that tests
     another one while both hold a test class of the same name.

   On `ktor-samples`, no edge from `postgres` ends in `mongodb` or `mvc-web`.
5. **WP-36 (#144), tests.** Add criteria: the source set rule, helpers at any
   depth, Kotest's `init` form, and a note for `AnnotationSpec`.
6. **WP-37 (#145), `kotlin-main`.** Add criteria: `vararg`, a file with both
   forms, `fun Application.main()` as a name that only resembles the real one,
   each row of the result table, and a run on `ktor-samples` that shows
   `fun main(args: Array<String>) = runBlocking { }` of `version-diff`.
7. **WP-38 (#146), `ktor`.** Add criteria: typed routes, `handle`, `query`,
   WebSockets, events, regular expressions, trailing slashes, each form of a
   method in rule 2, a method that does not fold, the counted notes, and a run
   on `ktor-samples` that shows the `CUSTOM` route of `opentelemetry`.
8. **WP-39 (#147), `spring-mvc`.** Move "an example shows this" to WP-40, which
   owns `examples/lending-kotlin/`. Add the counted notes and a run on
   `spring-petclinic-kotlin`.
9. **WP-40 (#148), proof.** `examples/lending-kotlin/` maps the fixtures, as
   "Fixtures" says, and shows `adapter: kotlin` beside `spring-mvc`. Add a
   criterion for its `counts.json`.
10. **WP-41 (#149), release.** Add `cli/src/cache.rs`,
    `cli/src/studio/setup.rs` and `cli/src/mcp/start.rs` to the owned files:
    they name the adapters by hand. Add criteria: the archive holds `lib/`
    beside the jar and the licence texts of the jars.

[kdoc]: https://kotlinlang.org/docs/kotlin-doc.html
[dokka-packages]: https://kotlinlang.org/docs/dokka-module-and-package-docs.html
[kmp-android]: https://kotlinlang.org/docs/multiplatform/multiplatform-android-layout.html
[kmp-hierarchy]: https://kotlinlang.org/docs/multiplatform/multiplatform-hierarchy.html
[junit]: https://docs.junit.org/6.1.3/writing-tests/definitions.html
[junit4]: https://junit.org/junit4/javadoc/latest/org/junit/Test.html
[kotlin-test]: https://kotlinlang.org/api/core/kotlin-test/kotlin.test/-test/
[testng]: https://testng.org/annotations.html
[kotest]: https://kotest.io/docs/framework/testing-styles.html
[kotlin-main]: https://kotlinlang.org/docs/basic-syntax.html
[kotlin-jvm]: https://kotlinlang.org/docs/java-to-kotlin-interop.html
[ktor-routing]: https://ktor.io/docs/server-routing.html
[ktor-resources]: https://ktor.io/docs/server-resources.html
[ktor-websockets]: https://ktor.io/docs/server-websockets.html
[ktor-sse]: https://ktor.io/docs/server-server-sent-events.html
[spring-mvc]: https://docs.spring.io/spring-framework/reference/web/webmvc/mvc-controller/ann-requestmapping.html
[jep498]: https://openjdk.org/jeps/498
