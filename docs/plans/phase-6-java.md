# Plan: phase 6, the Java adapter

This plan turns issue #21 (WP-13) into work. Read `AGENTS.md`,
`docs/schema.md`, `docs/adapters.md` and issue #21 first. It records the
design before the code, as `CONTRIBUTING.md` section 5 asks. It starts from
the design record in the issue's comments, and takes in the review of that
record: JDK 25 instead of 21, the doc format `javadoc` (added by #73), the
JDK 25 forms of `main`, calls in field initializers, split packages, and
on-demand imports.

## Decisions

1. **javac reads the code.** The adapter runs the JDK's own compiler through
   the Compiler Tree API (`com.sun.source`, module `jdk.compiler`): `parse`,
   then `analyze`, never `generate`. `Trees` gives the syntax tree with each
   name resolved; `DocTrees` gives the Javadoc as a tree and resolves each
   `{@link}`. The two alternatives fall short:
   - JavaParser and its symbol solver re-implement Java's rules for names,
     generics, lambdas and overloads. They lag behind new language
     versions, and their resolution fails on code that javac accepts.
   - Eclipse JDT holds the same knowledge as javac, but brings a large set
     of jars on its own release cycle, and a runtime dependency
     (AGENTS.md, "Ask first").

   javac needs nothing beyond the JDK, so the adapter has no runtime
   dependency at all, and every resolved edge counts as `exact`.
2. **The JDK: Temurin 25.0.5, the current LTS release.** The adapter's
   `Dockerfile` copies it from `eclipse-temurin:25.0.5_8-jdk`, pinned by
   digest. Maven 3.9.16 comes from `maven:3.9.16-eclipse-temurin-25`,
   pinned by digest, and builds the adapter. `maven.compiler.release` in
   `adapters/java/pom.xml` names the same major version, and
   `adapters/java/.java-version` names the full version for builds outside
   Docker; `adapters/java/pins` makes `scripts/check-pins.sh` check that
   they agree.
3. **The project under analysis needs no matching JDK.** javac 25 reads
   Java source of every level up to 25, Markdown doc comments (`///`)
   included. The option `release` passes `--release`, so that code written
   for an older JDK resolves against that JDK's API. Without it, javac
   reads the code at level 25, which accepts all older code apart from a
   few names that later releases made keywords (`_`, `yield`, `record` in
   some places).
4. **The build.** Maven builds the adapter into one jar,
   `adapters/java/target/acu-adapter-java.jar`, with no dependency inside.
   The tests use JUnit 6.1.3 and `com.networknt:json-schema-validator`
   3.0.8, both in the `test` scope only, so that the schema test reads
   `schema/atlas.schema.json` itself, as the other adapters' tests do.
   `pom.xml` pins every Maven plugin to an exact version.
5. **No change to the data format.** Every Java word goes to
   `languageKind`; every kind comes from the schema's lists. Docs take the
   format `javadoc`, both the `/** … */` form and the `///` form: the block
   tags and links follow Javadoc's rules in both, and only the body's markup
   differs (HTML in one, Markdown in the other). `markdown` alone would tell
   a reader nothing about the block tags.
6. **No build, no download, no run.** The adapter never runs Maven or
   Gradle, never runs the code under analysis, and makes no network call.
   It runs javac's `analyze` step only, which writes no class file.
   Annotation processors stay off (`-proc:none`).

## What the adapter reads

1. **Projects.** The adapter finds each `pom.xml`, `build.gradle` and
   `build.gradle.kts` under the root. Each makes a project. Where one folder
   holds both, the `pom.xml` wins. The adapter does not follow `<modules>`
   or `settings.gradle`; it finds every build file instead. Without any
   build file, the root makes one project.
2. **Names.** A `pom.xml` names its project with `artifactId`. A Gradle
   project takes `rootProject.name` from a `settings.gradle` or
   `settings.gradle.kts` beside it, else its folder's name. The root
   without a build file takes its folder's name.
3. **Files.** A project's files: every `.java` file under its folder,
   outside folders named `target`, `build`, `out` or `node_modules`, and
   folders whose names start with a dot. A file belongs to the nearest
   project above it. The request's `include` and `exclude` globs apply,
   relative to the root, as in the other adapters.
4. **Source folders.** A `pom.xml` may move its source folders
   (`sourceDirectory`, `testSourceDirectory`); a Gradle file names folders
   with `srcDir` and `srcDirs`, which the adapter reads as text. A folder
   that a build file names adds its files to the project, also when it sits
   outside the project's folder. A test source folder (`testSourceDirectory`,
   or a Gradle `srcDir` inside a block whose name contains `test` or
   `Test`) marks its files as test files.
5. **The option `sourceRoots`** lists folders, relative to the root. It
   replaces the search of item 3: the adapter reads only the `.java` files
   under those folders. Projects still come from the build files.
6. **The option `classpath`** lists jars and class folders; `classpathFile`
   names a file that holds such a list, separated by the system's path
   separator or by line breaks, as `mvn dependency:build-classpath
   -Dmdep.outputFile=…` writes it. Relative entries start at the root.
   With neither, the adapter runs without dependencies: outside types count
   as unknown, edges to them drop out, and a note counts the names that
   javac could not resolve.
7. **The option `sourcepath`** lists source folders, relative to the root,
   that javac reads on demand, to resolve names, but that the map never
   shows.
8. **The option `release`** passes `--release` to javac, such as `17`.
9. **Test files.** The request's `tests` globs, by default `**/src/test/**`,
   `**/*Test.java`, `**/*Tests.java` and `**/*IT.java`, and the test source
   folders of item 4. javac reads them, but the map holds none of their
   declarations: they give the `tests` section only.
10. **`module-info.java`** stays out of the compile, and a note names each
    one: the adapter compiles every file on the class path, where module
    rules do not hold.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A Maven or Gradle project, or the root | `java:mod:<name>` | `module`, "Maven project", "Gradle project" or "project" |
| A package: the unit | `java:pkg:<package>` | `package`, "package" |
| A file | `java:file:<path>` | `file`, "file" |

1. No source-root containers. A package may span several roots, so a root
   would split one package or give it two parents. The tree runs project →
   package → file; each file's path still shows its root.
2. Packages stay flat under their project. A package that two projects
   share (a split package) takes the project of its first file, by path;
   a note names each split package and its projects.
3. `package-info.java` gives its package's doc. The default package takes
   `java:pkg:(default)`, and its symbols `java:(default)#Name`.
4. Two projects with one name: the second and later gain `@<path>`.
5. Symbol IDs: `java:org.example.lending#Library.borrow`; nested types
   extend the path: `java:org.example.lending#Library.Shelf`.
6. Overloads add the erased parameter types by simple name, as Javadoc's
   anchors do: `Library.find(BookId)`, `Library.find(String,int)`. A method
   without an overload keeps the plain ID. So when someone adds an
   overload, the old method's ID changes, and tours and `atlas.yaml`
   entries that name it break; `acu check` reports the break. The limits
   list says so.
7. A constructor's path ends in `<init>`, with the same rule for
   overloads; its `name` holds the type's name.
8. Any duplicate that remains gains `@<file>:<line>`.

## Symbols

| Java | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class" |
| `record` | `class` | "record" |
| `interface` | `interface` | "interface" |
| `@interface` | `interface` | "annotation type" |
| `enum` | `enum` | "enum" |
| An enum constant | `constant` | "enum constant" |
| A method | `method` | "method" |
| An annotation element | `method` | "annotation element" |
| A constructor, a compact constructor | `constructor` | "constructor", "compact constructor" |
| A field | `field` | "field" |
| A `static final` field, or an interface's field | `constant` | "constant", with `value` for a compile-time constant |
| A record component | `field` | "record component" |
| The class of a compact source file | `class` | "implicit class" |

1. Modifiers as written, in the order of `javax.lang.model.element.Modifier`:
   `public`, `protected`, `private`, `abstract`, `default`, `static`,
   `sealed`, `non-sealed`, `final`, `transient`, `volatile`,
   `synchronized`, `native`, `strictfp`.
2. Annotations go to `annotations`, as written.
3. `exported`: `public`, or `protected` in a type that another package may
   extend (a class that is neither `final` nor `sealed`, not an enum and
   not a record), and every enclosing type exported. A member of an
   interface counts as `public`. An enum constant and a record component
   follow their type.
4. Signatures hold each parameter's type as written, with `refs`;
   `signature.text` holds the declaration without its annotations and body.
   `typeParams` holds a generic type's type parameters as written.
5. Implicit members (a default constructor, a record's accessors and
   canonical constructor, an enum's `values`), lambdas, anonymous classes
   and local classes make no symbols.
6. `satisfies` lists a type's supertypes outside the map, as written, such
   as `Comparable<Book>`, except `java.lang.Object`, `java.lang.Enum` and
   `java.lang.Record`.

## Docs

1. `DocTrees` parses each comment, `/** … */` and `///` alike. The format:
   `javadoc`.
2. HTML becomes blocks: `<p>` and blank lines split paragraphs; `<ul>`,
   `<ol>` and `<li>` make lists; `<pre>` and `{@snippet}` make code;
   `<h1>` to `<h6>` make headings; `<blockquote>` makes a quote. Inline,
   `<b>` and `<strong>` make strong text, `<i>` and `<em>` make emphasis,
   `<code>` and `{@code}` make code, and `<a href>` makes a link.
3. A Markdown body (`///`) becomes the same blocks: paragraphs, lists,
   fenced and indented code, headings and quotes, and inline code, links
   and emphasis.
4. `{@link}`, `{@linkplain}`, `@see` and Markdown reference links (`[Book]`,
   `[Book#title()]`) resolve through javac. A target on the map becomes a
   `sym:` link; any other target becomes code.
5. Block tags fill their fields: `@param` (`<T>` to `typeParams`),
   `@return` and `{@return}`, `@throws` and `@exception`, `@see`, `@since`,
   `@deprecated`. `@author`, `@version` and any other tag go to `tags`. An
   item with `@Deprecated` and no tag gets an empty `deprecated`.
6. The summary follows javac's first-sentence rule, or `{@summary}`.
7. A method without a doc that overrides a method of the map takes that
   method's doc.
8. A file takes as its doc the first comment above its package clause, its
   imports and its first type, in the format `plain`, as the Go and
   TypeScript adapters do; a licence header, and a comment that belongs to
   the first type, stay out. (Added during the work: without it, every Java
   file of a map shows no doc, and `tests/e2e/docs.mjs` fails on each.)

## Edges

All edges count as `exact`.

1. `calls`, from a method or constructor: method calls, `new`, `super(…)`,
   `this(…)`, and method references. Calls in lambdas, anonymous classes
   and local classes count for the enclosing member. A call through an
   interface points at the interface method, as in Go.
2. Calls in instance field initializers and instance initializer blocks
   count for each constructor of the class that does not start with
   `this(…)`, because javac runs those initializers in each such
   constructor. A class without an explicit constructor has no symbol to
   carry them, and static initializers run in no member: their calls make
   no edge, and the limits list says so.
3. `extends`: a class to its superclass; an interface to each interface it
   extends. `implements`: a class, record or enum to each interface it
   implements.
4. `overrides`: a method to each method of the map that it overrides
   (`Elements.overrides`), the nearest one along each line of supertypes.
5. `field_type`, `param_type`, `return_type`: to each type of the map that
   the declared type names, with type arguments, arrays, wildcard bounds
   and type-variable bounds.
6. `imports`: a package to each other package whose types its files name,
   in imports or in code. Outside packages go to `externalImports`; the
   JDK's packages stay out.

## Tests

1. JUnit 5 and 6 (`@Test`, `@ParameterizedTest`, `@RepeatedTest`,
   `@TestFactory`, `@TestTemplate`, and `@Nested` classes at any depth),
   JUnit 4 (`@Test`), and TestNG (`@Test` on a method, or on a class, which
   makes each of its public methods a test).
2. An annotation counts by its resolved type. Without the test library on
   the class path, it counts by the file's imports: a single-type import
   (`import org.junit.jupiter.api.Test;`), an on-demand import of its
   package (`import org.junit.jupiter.api.*;`), or a qualified name in the
   annotation itself.
3. Names join the enclosing classes and the method:
   `LibraryTest.Borrowing.refusesALentBook`.
4. Each symbol of the map that a test method's body names (a call, `new`,
   a type, a field) records the test against that symbol.

## Entry-point plugins

Annotations count as in the tests: by resolved type, else by a
single-type import, an on-demand import of their package, or a qualified
name.

1. `spring-mvc`: a class with `@Controller` or `@RestController`; its
   `@RequestMapping` gives a prefix. Each method with `@GetMapping`,
   `@PostMapping`, `@PutMapping`, `@DeleteMapping` or `@PatchMapping` makes
   an entry with that HTTP method; `@RequestMapping(method = …)` makes one
   per method it names, else `ANY`. Paths come from `value` or `path`, a
   string or an array; javac folds constants and `+`.
2. `jaxrs`: a class with `@Path`, from `jakarta.ws.rs` or `javax.ws.rs`;
   each method with `@GET`, `@POST`, `@PUT`, `@DELETE`, `@PATCH`, `@HEAD`
   or `@OPTIONS` makes an entry, and a method's own `@Path` extends the
   class's. A method with `@Path` alone (a sub-resource locator) makes no
   entry.
3. `java-main`: each `main` method that the JDK 25 launcher accepts:
   `void`, not `private`, with no parameter or one `String[]`, `static` or
   not. It makes a `cli` entry named after its class. picocli waits for a
   later change.

The Kotlin adapter may offer a Spring MVC plugin too. The two share no code
now; a Kotlin project names `adapter: kotlin` beside `spring-mvc` in
`atlas.yaml`.

## Notes

The output's notes list the limits, and add, when they apply:

1. how many names javac could not resolve, and how to add the
   dependencies;
2. each annotation of a known annotation processor in use (Lombok,
   MapStruct, AutoValue, Immutables, Dagger), whose generated members do
   not appear;
3. each split package and its projects;
4. each class that two files declare, of which javac keeps the first;
5. each file with a syntax error, and each `module-info.java`.

## Fixture, corpus and build

1. **Fixture**, `adapters/java/testdata/fixture`: an invented lending
   library. A Maven parent with two projects (`lending-core`,
   `lending-cli`), a Gradle project (`lending-web`), and Spring stand-ins
   in `adapters/java/testdata/stubs` on the `sourcepath`, so that the Spring
   plugin runs with resolved annotations. JAX-RS, JUnit and TestNG stay
   unresolved, so both modes run. It holds Markdown and HTML docs, overloads, records, enums,
   sealed types, generics, nested tests, a split package, on-demand imports
   and an instance `main`. A golden file, a schema test and named facts
   cover it. `examples/lending-java/atlas.yaml` maps it, with a count
   snapshot.
2. **Corpus**: `spring-projects/spring-petclinic` at commit `500158f` (29
   September 2026), under `corpus/java/spring-petclinic`, mapped without
   its dependencies. It has 50 Java files on Java 17 and Spring Boot. Its
   root holds both `pom.xml` and `build.gradle`, so the rule "the `pom.xml`
   wins" matters. `OwnerRepository` redeclares `findById`, so calls to it
   resolve; `save` comes from `JpaRepository` alone, so the
   `owners.save(…)` calls make no edge, and the tour does not claim them.
3. **Build and checks.** `adapters/java/check.sh` builds and tests the
   adapter with Maven, builds `acu`, maps the fixture and the corpus
   project, and compares both count snapshots. `adapters/java/Dockerfile`
   holds its toolchain: the JDK and Maven, beside the stable Rust and the
   Node that build `acu`. `.github/workflows/adapter-java.yml` runs it.
4. **Later.** The main `Dockerfile`, the release archives and this
   project's own map gain the Java adapter in a later issue. The stages that
   feed the shared `toolchain` stage will then need
   `--platform=$BUILDPLATFORM`, and the runtime image a JDK of the target
   platform, as `node-target` does. The jar holds no machine code, so the
   release can ship it beside `acu` once `acu` learns to run a jar with
   `java -jar`.

## Limits

1. Without the project's dependencies on the class path, edges to
   framework types drop out; edges between the project's own types stay.
2. Calls in static initializers, and in field initializers of a class
   without an explicit constructor, make no edge.
3. Annotation processors do not run, so Lombok and kin add no members.
4. Reflection, dependency injection and proxies hide what code runs; a call
   through an interface points at the interface method.
5. Adding an overload changes the ID of the method that had none.
6. One javac task holds a whole run; `JAVA_TOOL_OPTIONS` can raise the
   memory limit.
7. Two files that declare one class name give javac a duplicate; the second
   drops out, with a note.

## Answers to the open questions

1. **Maven and Gradle.** The adapter reads build files for project names
   and source folders only. Dependencies come from `classpath` or
   `classpathFile`, which a person writes with the build tool once.
2. **Annotation processors.** Skipped, and noted.
3. **The JDK.** The `Dockerfile` pins OpenJDK 25 (Temurin 25.0.5). The
   project under analysis needs no matching JDK; `release` covers older
   code.
