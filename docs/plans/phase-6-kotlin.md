# Plan: phase 6, the Kotlin adapter

This plan turns issue #27 (WP-20) into work. Read `AGENTS.md`,
`docs/schema.md`, `docs/adapters.md`, `docs/plans/phase-6-java.md` and
issue #27 first. It records the design before the code, as
`CONTRIBUTING.md` section 5 asks. It starts from the proposal in the issue,
corrects it where the tools differ from the proposal, and answers the
issue's three open questions.

## Decisions

1. **The Kotlin Analysis API reads the code, in standalone mode.** The
   Analysis API gives the K2 compiler's view of the code: each declaration
   as a symbol, each call and name resolved, the supertypes and the
   overridden members. The adapter builds one standalone session per run
   and asks it questions; it never asks the compiler for class files. The
   two alternatives fall short:
   - PSI with the older descriptor analysis (`kotlin-compiler-embeddable`,
     `TopDownAnalyzerFacadeForJVM`, the `BindingContext`) belongs to the K1
     frontend. Kotlin 2 compiles with K2, K1 receives no new language
     features, and its analysis code leaves the compiler step by step.
   - The K2 frontend's own tree (FIR) through `kotlin-compiler-embeddable`
     has no stable API at all, and gives no resolution queries: the adapter
     would walk compiler internals.

   **Stability.** Until Kotlin 2.2, JetBrains published the standalone
   Analysis API only to its own repository, as `*-for-ide` artifacts. Since
   2.5.0 it sits on Maven Central as one artifact,
   `org.jetbrains.kotlin:kotlin-analysis-api`. JetBrains still marks the
   standalone mode, and the newer resolution calls (`resolveSymbol`), as
   experimental. So the adapter pins the version exactly, keeps the session
   setup in one file (`Session.kt`), and lets the golden file catch any
   change of behaviour when someone moves the pin.
2. **Two JVM adapters, not one** (open question 1). The Java adapter
   (#21, WP-13) reads Java with javac and needs nothing beyond the JDK. The
   Kotlin adapter needs the Analysis API, about 90 MB of jars. One shared
   adapter would make every Java user carry the Kotlin compiler, and would
   join two readers that share no code: javac's trees and the Analysis
   API's symbols differ in every type. A mixed project names both adapters
   in `atlas.yaml`, on the same root. The Kotlin adapter still reads the
   project's `.java` files, as sources for resolution only, so a Kotlin call
   into Java code of the same project resolves. Such a call makes no edge:
   the Java symbol belongs to the Java adapter's map, and `acu` would count
   an edge to an ID from another adapter's run as dangling when that
   adapter does not run. The limits list says so.
3. **The toolchain.** The JDK (Temurin 25.0.5) and Maven 3.9.16 come from
   the same images, at the same digests, as the Java adapter's;
   `adapters/kotlin/pins` checks that the two Dockerfiles agree. Kotlin
   2.5.0, released on 2 December 2026, builds the adapter
   (`kotlin-maven-plugin`) and gives the Analysis API; one property in
   `pom.xml`, `kotlin.version`, names it for both. The adapter's classes
   target JVM 25.
4. **The build.** Maven builds the adapter's jar,
   `adapters/kotlin/target/acu-adapter-kotlin.jar`, and copies its
   libraries to `adapters/kotlin/target/lib/`. The jar's manifest names
   them on its class path, so `java -jar` runs it. The Kotlin standard
   library from that folder also serves the code under analysis, so
   `listOf` and `println` resolve without the project's dependencies.
5. **The doc format: `markdown`.** KDoc holds Markdown with block tags
   (`@param`, `@return` and so on). The schema knows no `kdoc` value, and
   this work package changes no contract. The block tags fill the doc's
   fields (`params`, `returns`, `throws`, `seeAlso`, `examples`, `tags`),
   so a reader loses nothing; the body takes Markdown's rules. A later
   contract change may add `kdoc`, as #73 added `javadoc`.
6. **No build, no download, no run.** The adapter never runs Gradle or
   Maven, never runs the code under analysis, and makes no network call.
   The Analysis API runs the compiler's frontend only. Compiler plugins
   (kotlinx.serialization, Compose, Parcelize, all-open, no-arg) and
   annotation processors (kapt, KSP) do not run.
7. **Libraries.** The adapter depends on `kotlin-stdlib` and
   `kotlin-analysis-api` at 2.5.0, and its tests on JUnit 6.1.3 and
   `com.networknt:json-schema-validator` 3.0.8, the versions that the Java
   adapter uses. `pom.xml` pins each library and each Maven plugin to an
   exact version (approved in the scrum of 2026-12-06). JSON reading and
   writing stays in the adapter's own code, as in the Java adapter.

## What the adapter reads

1. **Projects.** The adapter finds each `build.gradle.kts`, `build.gradle`
   and `pom.xml` under the root. Each makes a project. Where one folder
   holds two, the Gradle file wins: a Kotlin project builds with Gradle far
   more often. Without any build file, the root makes one project.
2. **Names.** A Gradle project takes `rootProject.name` from a
   `settings.gradle.kts` or `settings.gradle` beside it, else its folder's
   name. A `pom.xml` names its project with `artifactId`. The root without
   a build file takes its folder's name. Two projects with one name: the
   second and later gain `@<path>`.
3. **Files.** A project's files: every `.kt` file under its folder, outside
   folders named `build`, `target`, `out` or `node_modules`, and folders
   whose names start with a dot. A file belongs to the nearest project
   above it. The request's `include` and `exclude` globs apply, relative to
   the root. Scripts (`.kts`) stay out: the build scripts hold no code of
   the project.
4. **Java files.** Every `.java` file under the same folders joins the
   session as a source for resolution, and never reaches the map.
5. **Source sets.** A file's source set comes from its path:
   `src/<set>/kotlin/…` or `src/<set>/java/…`. Gradle's convention places
   Kotlin files in either. A set named `test`, or whose name ends in
   `Test`, holds tests (`commonTest`, `jvmTest`, `androidUnitTest`).
6. **Multiplatform.** The adapter reads `commonMain`, `jvmMain`, `main`,
   the `android…` sets, and every set whose name starts with none of the
   other platforms' words. It leaves out the sets that start with `js`,
   `wasm`, `native`, `apple`, `ios`, `macos`, `tvos`, `watchos`, `linux`,
   `mingw`, `posix` or `androidNative`: their code needs libraries of other
   platforms, which the JVM session cannot read. A note names each set
   left out. All sets of one project form one JVM module, so an `expect`
   declaration and its `actual` sit side by side.
7. **The option `sourceRoots`** lists folders, relative to the root. It
   replaces the search of item 3: the adapter reads only the `.kt` and
   `.java` files under those folders. Projects still come from the build
   files.
8. **The options `classpath` and `classpathFile`** give jars and class
   folders of the project's dependencies, as in the Java adapter:
   `classpathFile` names a file that holds such a list, separated by the
   system's path separator or by line breaks. Relative entries start at
   the root. Without them, outside types count as unknown, edges to them
   drop out, and a note counts the names that the session could not
   resolve.
9. **The option `jdkHome`** names the JDK whose classes the code sees. By
   default the adapter uses the JDK that runs it.
10. **Test files.** The request's `tests` globs, by default
    `**/src/test/**`, `**/src/*Test/**`, `**/*Test.kt` and `**/*Tests.kt`,
    and the test source sets of item 5. The session reads them, but the map
    holds none of their declarations: they give the `tests` section only.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A Gradle or Maven project, or the root | `kt:mod:<name>` | `module`, "Gradle project", "Maven project" or "project" |
| A package: the unit | `kt:pkg:<package>` | `package`, "package" |
| A file | `kt:file:<path>` | `file`, "file" |

1. **No source-set containers** (a correction of the proposal). A package
   spans source sets as a rule: `commonMain` and `jvmMain` share their
   packages, and so do `main` and the generated folders. A source-set
   container would split one package or give it two parents. The tree runs
   project → package → file; each file's path still shows its set.
2. Packages stay flat under their project. A package that two projects
   share takes the project of its first file, by path; a note names each
   such package. The default package takes `kt:pkg:(default)`, and its
   symbols `kt:(default)#Name`.
3. Kotlin lets many files of one package declare top-level items, so a
   symbol's ID names the package, not the file:
   `kt:org.example.lending#Library.borrow`. Nested types extend the path:
   `kt:org.example.lending#Library.Shelf`. A companion object keeps its
   name: `Library.Companion.open`.
4. An extension's path starts with its receiver's type, by simple name,
   without type arguments and without `?`: `fun Book.label()` takes
   `kt:org.example.lending#Book.label`. A member of the same name on `Book`
   would collide; item 7 then keeps the two apart.
5. Overloads add the parameter types as written, without type arguments:
   `Library.find(BookId)`, `Library.find(String,Int)`. A function without
   an overload keeps the plain ID. Adding an overload changes the old ID,
   as in the Java adapter; the limits list says so.
6. A constructor's path ends in `<init>`, with the same rule for
   overloads; its `name` holds the class's name.
7. Any duplicate that remains gains `@<file>:<line>`. An `actual`
   declaration shares its `expect` declaration's name, so the `actual` one
   takes this suffix, and the two link through an edge (see "Edges").

## Symbols

| Kotlin | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class" |
| `data class`, `value class`, `sealed class`, `inner class`, `abstract class`, `open class` | `class` | "data class", "value class", "sealed class", "class" for the rest |
| `enum class` | `enum` | "enum class" |
| An enum entry | `constant` | "enum entry" |
| `annotation class` | `class` | "annotation class" |
| `object`, `data object`, `companion object` | `class` | "object", "data object", "companion object" |
| `interface`, `fun interface`, `sealed interface` | `interface` | "interface", "fun interface", "sealed interface" |
| `typealias` | `type_alias` | "typealias", with `type` |
| A top-level function | `function` | "function", or "extension function" |
| A function in a class | `method` | "function", or "extension function" |
| A property, top-level or in a class | `property` | "property", or "extension property" |
| A `val` or `var` parameter of a primary constructor | `property` | "property" |
| A `const val` | `constant` | "constant", with `value` |
| A primary constructor, a secondary constructor | `constructor` | "primary constructor", "constructor" |

1. Modifiers as written, in the order of Kotlin's style guide: the
   visibility (`public`, `protected`, `internal`, `private`), then
   `expect`, `actual`, `final`, `open`, `abstract`, `sealed`, `const`,
   `external`, `override`, `lateinit`, `tailrec`, `vararg`, `suspend`,
   `inner`, `enum`, `annotation`, `fun`, `companion`, `inline`, `value`,
   `infix`, `operator`, `data`. A `var` property adds `var`, so a reader
   sees what may change.
2. Annotations go to `annotations`, as written, such as
   `@Deprecated("Use find")`.
3. `exported`: `public`, `internal`, or `protected` in a class that another
   package may extend (`open`, `abstract` or `sealed`), and every enclosing
   class exported. Kotlin has no package privacy: an `internal` item serves
   every package of its module, so code outside the unit may use it. A
   `private` item stays inside its file or class. An interface member counts
   as `public`. An enum entry follows its class.
4. `signature` holds each parameter's type as written, with `refs`;
   `optional` and `default` for a parameter with a default value; `rest`
   for `vararg`. An extension's receiver comes first, as a parameter named
   `this`. `results` holds the declared return type, or, without one, the
   type that the compiler inferred. `signature.text` holds the declaration
   without its annotations, its doc and its body.
5. `type` holds a property's or typealias's type, declared or inferred.
6. `typeParams` holds a class's type parameters as written, such as
   `<T : Comparable<T>>`.
7. Implicit members (a data class's `copy` and `componentN`, an enum's
   `entries`, a class's default constructor), local functions and classes,
   lambdas and anonymous objects make no symbols.
8. `satisfies` lists a class's supertypes outside the map, as written,
   such as `Comparable<Book>`, except `Any` and `Enum`.

## Docs

1. KDoc, in the format `markdown`. The body becomes blocks: paragraphs,
   lists, fenced and indented code, headings and quotes; inline: code
   spans, links, emphasis and strong text.
2. KDoc links, `[Book]`, `[Book.title]` and `[the book][Book]`, resolve
   through the session. A target on the map becomes a `sym:` link; any
   other target becomes code.
3. Block tags fill their fields: `@param` (to `typeParams` when it names a
   type parameter), `@return`, `@throws` and `@exception`, `@see`,
   `@since`, `@sample` (to `examples`, with the sample function's body when
   it sits on the map), and `@receiver` (a `param` named `this`). Any other
   tag, such as `@author` or `@suppress`, goes to `tags`.
4. `@property name` on a class gives the doc of that property, when the
   property has none of its own; `@constructor` gives the primary
   constructor's doc.
5. An item with `@Deprecated` gets `deprecated`, with the annotation's
   message.
6. The summary: the first sentence of the first paragraph.
7. A function or property without a doc that overrides one of the map
   takes that one's doc.
8. A file takes as its doc the first comment above its package clause, its
   imports and its first declaration, in the format `plain`, as the Java
   adapter does. A licence header, and the KDoc of the first declaration,
   stay out.

## Edges

All resolved edges count as `exact`.

1. `calls`, from a function, constructor or property: function calls,
   constructor calls, calls through operators (`a + b`, `a[i]`, `in`),
   callable references (`::save`), `super(…)` and `this(…)`, and the
   `getValue` and `setValue` of a delegated property. Calls in lambdas,
   local functions, anonymous objects and local classes count for the
   enclosing member.
2. Where a call sits:
   - In a function's body or its parameters' defaults: for the function.
   - In a property's initializer, delegate or accessors: for the property.
     Kotlin's accessors have no symbols of their own, and a reader looks
     for a property's code at the property.
   - In an `init` block: for the primary constructor; a class without one
     gives them to each secondary constructor that does not start with
     `this(…)`. A class with neither has no symbol to carry them; the
     limits list says so.
3. A call through an interface points at the interface's member, as in Go
   and Java.
4. `extends`: a class to its superclass; an interface to each interface it
   extends. `implements`: a class or object to each interface it
   implements, also through delegation (`: Store by store`).
5. `implements`, from an `actual` declaration to its `expect` declaration.
   No edge kind names this pair; `implements` reads right for it, because
   the `actual` declaration supplies the code that the `expect` one
   promises. A note counts the pairs.
6. `overrides`: a function or property to each one of the map that it
   overrides, the nearest one along each line of supertypes.
7. `field_type`: a property to each type of the map that its type names.
   `param_type` and `return_type`: a function or constructor to each type
   of the map that a parameter (the receiver included) or its result
   names. Type arguments, nullable types and function types count.
8. `imports`: a package to each other package of the map that its files
   name, in imports or in code. Outside packages go to `externalImports`;
   the packages of Kotlin's and the JDK's own libraries (`kotlin`,
   `kotlin.*`, `java.*`, `javax.*`, `jdk.*`, `sun.*`) stay out.

## Tests

1. JUnit 4, 5 and 6 and TestNG: a function with `@Test`,
   `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory` or
   `@TestTemplate`, in a class at any depth, `@Nested` classes included.
   `kotlin.test.Test` counts: on the JVM it names JUnit's annotation.
2. An annotation counts by its resolved type. Without the test library on
   the class path, it counts by the file's imports: a single-name import,
   an on-demand import of its package, or a qualified name in the
   annotation itself.
3. Kotest: a class that extends one of Kotest's spec styles (`FunSpec`,
   `StringSpec`, `DescribeSpec`, `ShouldSpec`, `BehaviorSpec`, `FreeSpec`,
   `WordSpec`, `FeatureSpec`, `ExpectSpec`, `AnnotationSpec`), by resolved
   type or by import. In the lambda of its constructor, each call of the
   style's words (`test`, `context`, `describe`, `it`, `should`, `given`,
   `when`, `then`, `feature`, `scenario`, `expect` and their capitalised
   forms) with a string first argument and a lambda last, each
   `"name" { }`, and each `"name" - { }` makes a test or a container of
   tests. The innermost ones count as tests. `AnnotationSpec` uses `@Test`,
   as in item 1.
4. Names join the enclosing classes and the method with dots, as in
   `LibraryTest.Borrowing.refusesALentBook`; a Kotest test joins its spec
   and its containers with ` > `, as in
   `LibrarySpec > borrowing > refuses a lent book`.
5. Each symbol of the map that a test's body names (a call, a constructor,
   a type, a property) records the test against that symbol.

## Entry-point plugins

1. `kotlin-main`: each `main` function that the JVM can start: top-level,
   with no parameter or one `Array<String>`, returning `Unit`, `suspend` or
   not; or `@JvmStatic` in an object or companion object, with one
   `Array<String>`. It makes a `cli` entry named after the JVM class that
   holds it: the file's class (`LendCtlKt`, or the name in
   `@file:JvmName`), or the object's class.
2. `ktor`: Ktor's routing DSL. A call `routing { }` starts a block;
   inside it, `route("/x") { }` adds a prefix, and `get`, `post`, `put`,
   `delete`, `patch`, `head` and `options` with a path, or without one,
   make an entry for that HTTP method. `route("/x", HttpMethod.Post) { }`
   and `method(HttpMethod.Get) { }` name the method of the routes inside.
   A function whose receiver names `Route` or `Routing` holds routes as
   well; a call to such a function of the map inside a block carries the
   block's prefix into it, and one that no block calls starts at `/`. The
   handler sits inline, so `handler` names the function that registers
   the route, with `inline: true`. A call counts by its resolved function
   in `io.ktor.server.routing` or `io.ktor.server.application`; without Ktor on the class
   path, it counts by name, unless it resolves to a function of the
   project.
3. `spring-mvc`: as in the Java adapter. A class with `@Controller` or
   `@RestController`; its `@RequestMapping` gives a prefix. Each function
   with `@GetMapping`, `@PostMapping`, `@PutMapping`, `@DeleteMapping` or
   `@PatchMapping` makes an entry with that HTTP method;
   `@RequestMapping(method = …)` makes one per method it names, else `ANY`.
   Paths come from `value` or `path`: a string, an array, or constants
   that the compiler folds. The Java adapter's manifest owns the name
   `spring-mvc`, so `acu` runs it with the Java adapter by default. A
   Kotlin project names `adapter: kotlin` beside it in `atlas.yaml`.
4. **Android components: not now** (a correction of the proposal). An
   activity is a screen; the schema's entry-point kinds (`http`, `cli`,
   `message`, `job`, `grpc`) hold no kind for it, and a new kind changes
   the contract. A later issue can add the kind and the plugin together.
   Jetpack Compose's `@Composable` functions wait for a later step, as the
   proposal says.

`kotlin-main` and `ktor` go into `adapters/kotlin/acu-adapter.json`.

## Notes

The output's notes list the limits, and add, when they apply:

1. how many names the session could not resolve, and how to add the
   dependencies;
2. each annotation in use of a known compiler plugin or annotation
   processor whose generated members do not appear: `@Serializable`
   (kotlinx.serialization), `@Parcelize`, `@JsonClass` (Moshi's codegen),
   Dagger's and Hilt's `@Component`, `@Module` and `@HiltAndroidApp`, and
   Room's `@Dao`, `@Database` and `@Entity`;
3. each package that two projects share, and its projects;
4. each source set left out (item 6 of "What the adapter reads");
5. the count of `expect` and `actual` pairs;
6. each file with a syntax error.

## Answers to the open questions

1. **One JVM adapter or two?** Two; see decision 2.
2. **Generated code (kapt, KSP, the Compose compiler).** No generator runs.
   The search of item 3 skips `build/`, where Gradle writes generated
   sources, so generated classes stay off the map, names that point at them
   stay unresolved, and a note names the annotations that ask for them. A
   person who wants them on the map runs the build once and lists the
   generated folder, such as `build/generated/ksp/main/kotlin`, in
   `sourceRoots`. The Compose compiler rewrites function bodies, not
   declarations, so `@Composable` functions appear as written.
3. **Android resources and `R` classes.** The adapter reads no resources and
   no `AndroidManifest.xml`. `R` classes come from the Android build, so
   names such as `R.layout.main` stay unresolved and count in the note of
   item 1 of "Notes". With `android.jar` and the generated `R.jar` in
   `classpath`, they resolve, and still make no edge: they sit outside the
   map.

## Fixture, corpus and build

1. **Fixture**, `adapters/kotlin/testdata/fixture`: an invented lending
   library, the same story as the other adapters' fixtures. A Gradle build
   with three projects: `lending-core` (multiplatform, with `commonMain`,
   `jvmMain`, `jsMain` and `commonTest`), `lending-web` (Ktor routes and a
   Spring controller) and `lending-cli` (`main` functions), plus a Maven
   project, `lending-report`, with a Java file that Kotlin code calls.
   Small stubs in `adapters/kotlin/testdata/stubs` stand in for Ktor's and
   Spring's names, so that both plugins run with resolved calls, and for
   JUnit 5; Kotest stays unresolved, so both ways of counting run. The
   fixture uses every feature above. A golden file, a schema test and named
   facts cover it. `examples/lending-kotlin/atlas.yaml` maps it, with a
   count snapshot.
2. **Corpus**: `square/moshi` at commit `fda59ac` (10 December 2026, Apache
   License 2.0), under `corpus/kotlin/moshi`, mapped without its
   dependencies. Its core, `moshi`, mixes Kotlin and Java, with Kotlin
   files in `src/main/java`, so the source-set rule and the Java sources
   both matter. The config maps `moshi`, `moshi-adapters` and
   `moshi-kotlin`, and leaves out the code generator, the test projects,
   the examples and `src/main/java16`, which declares `RecordJsonAdapter` a
   second time for Java 16.
3. **Build and checks.** `adapters/kotlin/check.sh` builds and tests the
   adapter with Maven, builds `acu`, maps the fixture and Moshi, and
   compares both count snapshots. `adapters/kotlin/Dockerfile` holds its
   toolchain: the JDK and Maven, beside the stable Rust and the Node that
   build `acu`. `.github/workflows/adapter-kotlin.yml` runs it.
4. **Later.** The main `Dockerfile`, the release archives and this
   project's own map gain the Kotlin adapter in a later issue, as for the
   Java adapter. The release would ship the jar and its `lib/` folder in
   one folder beside `acu`.

## Limits

1. Without the project's dependencies on the class path, edges to
   framework types drop out; edges between the project's own types stay.
2. Calls from Kotlin into the project's Java code resolve, but make no
   edge: the Java code belongs to the Java adapter's map.
3. Compiler plugins and annotation processors do not run, so the members
   that they generate do not appear.
4. Source sets of other platforms than the JVM stay out.
5. Calls in an `init` block of a class without any explicit constructor
   make no edge.
6. Reflection, dependency injection and proxies hide what code runs; a
   call through an interface points at the interface's member.
7. Adding an overload changes the ID of the function that had none.
8. One session holds a whole run; `JAVA_TOOL_OPTIONS` can raise the memory
   limit.
