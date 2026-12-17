# The Java adapter

This file holds the decisions and the limits of the Java adapter,
`adapters/java`. [`../adapters.md`](../adapters.md) holds what every
adapter shares: the protocol, the tests, and how to ship an adapter.
[`../plans/phase-6-java.md`](../plans/phase-6-java.md) records the design
and the alternatives.

## Java (done)

The Java adapter, `adapters/java`, runs on JDK 25 (Temurin 25.0.5) and
reads code with the JDK's own compiler, through the Compiler Tree API
(`com.sun.source`). It parses and analyzes, but never generates a class
file. It never runs Maven, Gradle or the code under analysis, runs no
annotation processor, and makes no network call. It needs no library
beside the JDK, so every resolved edge counts as `exact`. On Spring
PetClinic the counts sit in `examples/spring-petclinic/counts.json`.

`mvn -f adapters/java/pom.xml package` builds the adapter into one jar,
`adapters/java/target/acu-adapter-java.jar`; inside this repository, `acu`
runs it with `java -jar`. A JDK 25 must sit on the `PATH`.
`adapters/java/Dockerfile` holds the toolchain that CI uses, and
`adapters/java/check.sh` runs the checks in it.

### What it reads

1. **Projects.** Each `pom.xml`, `build.gradle` and `build.gradle.kts` under
   the root makes a project. Where one folder holds both, the `pom.xml`
   wins. The adapter does not follow `<modules>` or `settings.gradle`; it
   finds every build file instead. Without any build file, the root makes
   one project. A project with no Java file of its own makes no container.
2. **Names.** A `pom.xml` names its project with `artifactId`. A Gradle
   project takes `rootProject.name` from a `settings.gradle` or
   `settings.gradle.kts` beside it, else its folder's name.
3. **Files.** Every `.java` file under the root that `include` and
   `exclude` allow, outside folders named `target`, `build`, `out` and
   `node_modules`, and folders whose names start with a dot. A file belongs
   to the nearest project above it.
4. **Source folders.** A `pom.xml` may move its folders with
   `sourceDirectory` and `testSourceDirectory`. A Gradle file names folders
   with `srcDir` and `srcDirs`, which the adapter reads as text. A folder
   that a build file names adds its files to the project, also when it sits
   outside the project's folder. A test source folder
   (`testSourceDirectory`, or a Gradle folder inside a block whose name
   holds `test` or `Test`) marks its files as test files.
5. **Test files** also match the request's `tests` globs, by default
   `**/src/test/**`, `**/*Test.java`, `**/*Tests.java` and `**/*IT.java`.
   javac reads them, but the map holds none of their declarations: they
   give the `tests` section only.
6. **`module-info.java`** stays out of the compile, and a note names each
   one: the adapter compiles every file on the class path, where the rules
   of modules do not hold.
7. **A syntax error** keeps its file out of the map, and a note names the
   file. javac still analyzes the other files.

### Options

The `options` of a language entry in `atlas.yaml`:

| Option | Holds |
| --- | --- |
| `sourceRoots` | Folders, relative to the root. The adapter reads only the `.java` files under them, instead of the search of "What it reads", item 3. Projects still come from the build files. |
| `classpath` | Jars and class folders that javac reads for the project's dependencies. Relative entries start at the root. |
| `classpathFile` | A file that holds such a list, one entry per line or separated by the system's path separator, as `mvn dependency:build-classpath -Dmdep.outputFile=cp.txt` writes it. |
| `sourcepath` | Source folders that javac reads on demand to resolve names. The map never shows them. |
| `release` | The Java release for `--release`, such as `17`. Code for an older JDK then resolves against that JDK's API. Without it, javac reads the code at level 25. |

Without `classpath` and `classpathFile`, javac runs without the project's
dependencies: their types count as unknown, edges to them drop out, and a
note counts the names that javac could not resolve. Edges between the
project's own types stay.

### Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A Maven or Gradle project, or the root | `java:mod:<name>` | `module`, "Maven project", "Gradle project" or "project" |
| A package: the unit | `java:pkg:<package>` | `package`, "package" |
| A file | `java:file:<path>` | `file`, "file" |

1. The tree runs project, package, file. Source folders make no
   container: a package may span several of them.
2. A package that two projects share (a split package) sits under the
   project of its first file, by path. A note names each split package and
   its projects.
3. `package-info.java` gives its package's doc. The default package takes
   the ID `java:pkg:(default)`.
4. Two projects with one name: the second and later gain `@<path>`.
5. Symbol IDs join the package and the path of names:
   `java:org.example.lending#Library.borrow`. A nested type extends the
   path: `java:org.example.lending#Loan.Open`.
6. Overloads add the erased parameter types by simple name, as Javadoc's
   anchors do: `Library.find(BookId)`, `Library.find(String,int)`. A method
   without an overload keeps the plain ID.
7. A constructor's path ends in `<init>`, with the same rule for
   overloads: `Library.<init>(Store)`. Its `name` holds the type's name.
8. Any duplicate that remains gains `@<file>:<line>`.

### Symbols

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

1. `modifiers` holds the modifiers as written, in the order of
   `javax.lang.model.element.Modifier`. The implicit class has none.
2. `annotations` holds the annotations as written.
3. `exported`: `public`, or `protected` in a type that another package may
   extend (a class that is neither `final` nor `sealed`, not an enum and not
   a record), with every enclosing type exported. A member of an interface
   counts as `public`.
4. `signature.text` holds the declaration without its annotations and its
   body. Each parameter's type stays as written, with `refs` to the types
   of the map. `typeParams` holds a generic type's type parameters.
5. `satisfies` lists a type's supertypes outside the map, as written, such
   as `Comparable<Book>`. `Object`, `Enum` and `Record` stay out.
6. Implicit members (a default constructor, a record's accessors and
   canonical constructor, an enum's `values`), lambdas, anonymous classes
   and local classes make no symbols.

### Docs

1. javac's `DocTrees` parses each doc comment, the `/** … */` form and the
   `///` form alike. Both take the format `javadoc`: the block tags and the
   links follow Javadoc's rules in both, and only the body's markup differs.
2. An HTML body becomes blocks: `<p>` and blank lines split paragraphs;
   `<ul>`, `<ol>` and `<li>` make lists; `<pre>` and `{@snippet}` make
   code; `<h1>` to `<h6>` make headings; `<blockquote>` makes a quote.
   Inline, `<b>` and `<strong>` make strong text, `<i>` and `<em>` make
   emphasis, `<code>` and `{@code}` make code, `{@value}` gives the
   constant's value, and `<a href>` makes a link.
3. A Markdown body (`///`) becomes the same blocks: paragraphs, lists,
   fenced and indented code, headings and quotes, with inline code, links
   and emphasis.
4. `{@link}`, `{@linkplain}`, `@see` and Markdown reference links (`[Book]`,
   `[Book#title()]`) resolve through javac. A target on the map becomes a
   `sym:` link; any other target becomes code.
5. Block tags fill their fields: `@param` (`<T>` goes to `typeParams`),
   `@return` and `{@return}`, `@throws` and `@exception`, `@see`, `@since`
   and `@deprecated`. `@author`, `@version` and any other tag go to `tags`.
   An item with `@Deprecated` and no tag gets an empty `deprecated`.
6. The summary follows javac's first-sentence rule, or `{@summary}`.
7. A method without a doc that overrides a method of the map takes that
   method's doc.
8. A file takes as its doc the first comment above its package clause, its
   imports and its first type, in the format `plain`, as the Go and
   TypeScript adapters do. A licence header stays out. So does a doc
   comment right above the first type, and a comment that touches it: both
   belong to the type. In `package-info.java`, the doc comment above the
   package clause goes to the package, not to the file.

### Edges

All edges count as `exact`.

1. `calls`, from a method or a constructor: method calls, `new`,
   `super(…)`, `this(…)` and method references. Calls in lambdas,
   anonymous classes and local classes count for the member around them.
2. A call through an interface or a base class points at that type's
   method. The viewer follows `implements`, `extends` and `overrides`.
3. Calls in instance field initializers and instance initializer blocks
   count for each constructor of the class that does not start with
   `this(…)`, because the JVM runs those initializers in each such
   constructor.
4. `extends`: a class to its superclass; an interface to each interface it
   extends. `implements`: a class, record or enum to each interface it
   implements.
5. `overrides`: a method to each method of the map that it overrides, the
   nearest one along each line of supertypes.
6. `field_type`, `param_type`, `return_type`: to each type of the map that
   the declared type names, through type arguments, arrays, wildcard bounds
   and type-variable bounds.
7. `imports`: a package to each other package of the map whose types its
   files name, in imports or in code. Outside packages go to
   `externalImports`; the JDK's packages stay out.

### Tests

1. JUnit 5 and 6 (`@Test`, `@ParameterizedTest`, `@RepeatedTest`,
   `@TestFactory`, `@TestTemplate`, and `@Nested` classes at any depth),
   JUnit 4 (`@Test`), and TestNG (`@Test` on a method, or on a class, which
   makes each of its public methods a test).
2. An annotation counts by its resolved type. Without the test library on
   the class path, it counts by the file's imports: a single-type import, an
   on-demand import of its package, or a qualified name in the annotation
   itself.
3. A test's name joins the classes around it and the method:
   `LibraryTest.Borrowing.refusesALentBook`.
4. Each symbol of the map that a test method's body names (a call, `new`,
   a type, a field) records the test against that symbol.

### Entry-point plugins

Annotations count as in the tests: by resolved type, else by a
single-type import, an on-demand import of their package, or a qualified
name. javac folds constants and `+` in their values, so a path may come
from a constant in another file.

1. `spring-mvc`: a class with `@Controller` or `@RestController`; its
   `@RequestMapping` gives a prefix. Each method with `@GetMapping`,
   `@PostMapping`, `@PutMapping`, `@DeleteMapping` or `@PatchMapping` makes
   an `http` entry with that method. `@RequestMapping(method = …)` makes one
   entry for each method it names, else one entry with `ANY`. Paths come
   from `value` or `path`, a string or an array.
2. `jaxrs`: a class with `@Path`, from `jakarta.ws.rs` or `javax.ws.rs`.
   Each method with `@GET`, `@POST`, `@PUT`, `@DELETE`, `@PATCH`, `@HEAD`
   or `@OPTIONS` makes an `http` entry, and the method's own `@Path`
   extends the class's. A method with `@Path` alone (a sub-resource
   locator) makes no entry.
3. `java-main`: each `main` method that the JDK 25 launcher accepts:
   `void`, not `private`, with no parameter or one `String[]`, `static` or
   not. It makes a `cli` entry named after its class. A compact source file
   gives the name of its file.

### Notes

Besides the limits below, the output's notes name, when they apply:

1. how many names javac could not resolve, and the options that add the
   dependencies;
2. each annotation of a known annotation processor in use (Lombok,
   MapStruct, AutoValue, Immutables, Dagger), whose generated members do
   not appear;
3. each split package and its projects;
4. each class that two files declare, of which javac keeps the first;
5. each file with a syntax error, and each `module-info.java`.

### Limits

The output's notes list these limits, and the help text repeats them:

1. Without the project's dependencies on the class path (`classpath` or
   `classpathFile`), edges to framework and library types drop out; edges
   between the project's own types stay.
2. A call through an interface or a base class points at that type's
   method.
3. Calls in static initializers, and in field initializers of a class
   without an explicit constructor, make no edge: no symbol of the map runs
   them.
4. Annotation processors do not run, so Lombok, MapStruct and kin add no
   members.
5. Reflection, dependency injection and proxies hide what code runs; the
   map shows only the calls that the code writes. Spring Data writes a
   repository's methods at run time, so a call to an inherited method such
   as `save` gets no edge.
6. A method's ID holds its parameter types only when an overload shares its
   name, so adding an overload changes the ID of the method that had none.
   Tours and `atlas.yaml` entries that name the old ID break; `acu check`
   reports the break.
7. Lambdas, anonymous classes and local classes make no symbols; their
   calls count for the member around them.

One javac task holds a whole run. On a large project, raise the memory
limit with `JAVA_TOOL_OPTIONS=-Xmx4g`.
