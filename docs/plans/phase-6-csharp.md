# Plan: phase 6, the C# adapter

This plan turns issue #24 (WP-16) into work. Read `AGENTS.md`,
`docs/schema.md`, `docs/adapters.md` and issue #24 first. It corrects the
issue's proposal where the proposal falls short, answers its three open
questions, and records each choice. `docs/adapters/csharp.md` describes the
adapter as built.

## Decisions

1. **A .NET program on Roslyn.** The adapter, `adapters/csharp`, runs on
   .NET 10 and reads code with Roslyn (`Microsoft.CodeAnalysis.CSharp`), the
   C# compiler as a library. Roslyn's semantic model binds every name, so a
   call that binds gives an `exact` edge.
2. **No MSBuild, no restore, no build.** The adapter reads each `.csproj`
   and the nearest `Directory.Build.props` above it as XML, and builds one
   compilation per project in memory: the project's `.cs` files, the
   reference assemblies of the .NET SDK that runs the adapter, and the
   compilations of the projects it references. It never runs `dotnet`,
   MSBuild or the code under analysis, and it downloads nothing.
   `MSBuildWorkspace`, the proposal's first choice, needs a restored
   project, and a restore downloads packages and runs the project's own
   build logic. The issue's acceptance criteria rule out both.
3. **Package references stay unresolved.** Without a restore, a type from a
   NuGet package stays unknown to Roslyn, and a call into it makes no edge.
   Calls between the project's own code still bind, because both sides sit
   in the compilations. The run's notes name the packages and count the
   call sites that bound to the map, to outside code, and to nothing. The
   option `references` names folders or files of assemblies, such as the
   output of an earlier build, for a reader who wants more.
4. **The SDK's reference packs stand in for the target framework.** Every
   project compiles against `Microsoft.NETCore.App.Ref` from the SDK's
   `packs` folder, and a web project also against
   `Microsoft.AspNetCore.App.Ref`. Without the packs, the runtime's own
   assemblies stand in, and a note says so.
5. **What the SDK would generate, the adapter writes.** `ImplicitUsings`
   adds the SDK's global usings (more for `Microsoft.NET.Sdk.Web` and
   `Microsoft.NET.Sdk.Worker`), `Using` items add theirs, and
   `InternalsVisibleTo` items add the attribute. The target framework
   defines the SDK's preprocessor symbols, such as `NET8_0_OR_GREATER`.
6. **No change to the data format.** Every C# word goes to
   `languageKind`. The kinds come from the schema's lists, and doc comments
   use the format `xmldoc`, which the schema already lists.
7. **Every library dependency pinned exactly** (scrum of 2026-12-06):
   Roslyn at `[5.12.0]`, with NuGet lock files that `check.sh` restores in
   locked mode. The tests need no test framework and no JSON Schema
   package: a console program runs them, with a small schema checker of
   its own, as the Python adapter does.

## Answers to the open questions

1. **Source generators: skip them, with a note.** A generator runs inside
   a build, and its output sits in `obj/` or in memory, never in the
   repository. Running one means loading and running a package's code,
   which a map of untrusted code must not do. The notes say that code
   from generators does not appear, and a partial member without a body
   stays as declared. The SDK's own generated files (global usings,
   `InternalsVisibleTo`) count as SDK behaviour, not as generators, and the
   adapter writes them itself (decision 5).
2. **The SDK: .NET 10 (LTS), 10.0.404, and `global.json` need not agree.**
   `adapters/csharp/Dockerfile` pins
   `mcr.microsoft.com/dotnet/sdk:10.0.404-noble` by digest, and
   `adapters/csharp/global.json` names the same version
   (`adapters/csharp/pins` checks it). The adapter never runs the SDK that a
   project's `global.json` asks for, so that file plays no part. Roslyn
   5.12 reads C# 14 and every older version, so a project for an older SDK
   parses. A project that targets an older framework compiles against the
   .NET 10 packs; an API that only the older framework has stays unresolved
   (a limit).
3. **A mode without MSBuild and restore: the only mode.** Decision 2
   answers this. The adapter still needs the SDK's `packs` folder at run
   time, so a release that ships the adapter ships the SDK, as the decision
   of 2026-12-11 says, though for the packs, not for `MSBuildWorkspace`.

## Corrections to the proposal

1. **Container kinds.** The schema has no kind "project" or "solution".
   A project takes `kind: "package"` with `languageKind: "project"`. The
   adapter reads no `.sln` file: the projects under the root form the map,
   and a solution adds nothing that the projects lack. Files outside every
   project form one project named after the root folder, with
   `languageKind: "folder"`.
2. **The unit: a namespace inside a project.** The proposal suggests the
   namespace, and the adapter follows it, but one namespace often spans
   several projects (a library and its web host both use `Lending`). So the
   unit names both: `cs:ns:<assembly>/<namespace>`. Its path takes the
   deepest folder that holds every file of the namespace in that project.
   Folders make no containers, because C# readers navigate by namespace.
   A second project of one assembly name takes `<assembly>@<project file>`
   in its IDs, and a compilation name of its own.
3. **IDs: `@file:line` for overloads, not a signature.** `docs/schema.md`
   section 3 gives every adapter one rule for two declarations of one
   name: the second gains `@<file>:<line>`. A signature in the ID would
   change when a parameter's type changes, which breaks links more often.
   The first overload, in file and line order, keeps the plain ID. Generic
   arity follows the same rule: `Result<T>` takes `cs:Lending#Result`.
4. **Partial types.** A partial type makes one symbol. Its location comes
   from the part with the doc comment (else the first part), and each of
   its members keeps its own file. Each file that holds a part gets a file
   container.
5. **Edge names.** The schema names the type edges `field_type`,
   `param_type` and `return_type`, not `field`, `param` and `result`.
6. **Kinds of the proposal's words.**
   - `record` takes `kind: "class"`, a `record struct` takes `struct`.
   - `delegate` takes `kind: "type"`.
   - An enum member takes `constant`, with `languageKind: "enum member"`.
   - An indexer takes `property`; an operator and a conversion operator
     take `method`.
   - An extension method keeps `method`, with `languageKind: "extension
     method"`; a member of a C# 14 `extension` block takes "extension
     method" or "extension property".
   - `namespace` makes a container, not a symbol.
   - Top-level statements make one symbol `Main`, `kind: "function"`,
     `languageKind: "top-level statements"`.
7. **Calls.** A property read or write counts as a call of the property,
   as an accessor runs code. An event's `+=` and `Invoke` make no edge.
   A method group that the code names, such as a route handler, counts as
   a call; a local function or a lambda counts for the method around it.
   Calls in field initializers, attribute arguments and default values
   make no edge, because no callable on the map runs them.
8. **Plugin names.** `main` alone reads as a word of every language, so
   the plain plugin takes the name `csharp-main`, as `python-main` does.
   The ASP.NET Core plugin takes `aspnetcore`.

## What the adapter reads

1. Every `.cs` file under the root that `include` and `exclude` allow. It
   skips folders whose names start with a dot, `bin`, `obj` and
   `node_modules`.
2. Every `.csproj` under the root. A file belongs to the project in the
   deepest folder above it. `Compile Remove` and `Compile Include` (with
   `EnableDefaultCompileItems` false) apply.
3. Properties and items without a `Condition`. An element with a
   condition stays unread, since only MSBuild can judge it.
4. Razor files (`.razor`, `.cshtml`) stay out; a note counts them.

## Docs

XML documentation comments (`///` and `/** */`) become the normal form:
`summary` gives the summary and the first blocks, `remarks` more blocks,
`param`, `typeparam`, `returns`, `value`, `exception` (with the type's
name), `example` with `code`, `seealso`, and `list` as a list block.
`see cref` and `seealso cref` bind with the semantic model and become links
to symbols on the map, or code spans for outside names; `see href` becomes
a web link; `see langword` and `c` become code spans. `inheritdoc` copies
the doc of the member it names with `cref`, else of the overridden or
implemented member, else of the base type; a tag `inheritdoc` says where the
text came from. `[Obsolete]` sets `deprecated`. A record's positional
property takes the record's `param` text for it.

## Tests

1. A project holds tests when it sets `IsTestProject`, references an
   xUnit, NUnit or MSTest package, or matches the request's `tests` globs.
   Files that match those globs count as test files in any project.
2. A test method carries `[Fact]`, `[Theory]` (xUnit), `[Test]`,
   `[TestCase]`, `[TestCaseSource]` (NUnit), `[TestMethod]` or
   `[DataTestMethod]` (MSTest). The adapter matches the attribute by name,
   so the frameworks need no restore.
3. Each symbol of the map that a test method uses lists the test, by its
   full name as `dotnet test` writes it. Test code makes no symbols and no
   edges.

## Entry-point plugins

1. **`aspnetcore`.** Minimal APIs: `MapGet`, `MapPost`, `MapPut`,
   `MapDelete`, `MapPatch`, `Map` and `MapMethods` on a route builder of
   ASP.NET Core, with a constant pattern. The prefixes of `MapGroup` calls
   join in front, followed through locals, fluent calls, and the callers of
   a method that takes the builder as a parameter. A lambda handler makes
   an inline route of the registering method; a method group names its
   method. Controllers: a public class with `[ApiController]` or
   `[Controller]`, a base named `Controller` or `ControllerBase`, or a name
   that ends in `Controller`. Each public action with `[HttpGet]` and kin,
   `[AcceptVerbs]` or `[Route]` makes a route under the class's `[Route]`.
   The route, the area and the actions of a base class count too.
   `[controller]`, `[action]` (without `Async`) and `[area]` take their
   values; a template that starts with `/` or `~/` ignores the class route;
   `[NonAction]` and `[NonController]` keep code off.
2. **`csharp-main`.** The top-level statements of a project, else each
   static `Main` of a project that builds a program. The entry point takes
   the assembly's name: `cli:lendctl`.

## Fixture and tests

`adapters/csharp/testdata/fixture` holds an invented lending library in
four projects: `Lending` (records, a record struct, a struct with operators,
enums, a delegate, an interface, an abstract base, a partial class across
two files, a partial method, overloads, a local function, an extension
method and a C# 14 extension block, an indexer, a static constructor,
`inheritdoc`, `[Obsolete]`, `Compile Remove`, two namespaces in one file),
`Lending.Web` (top-level statements, route groups through a parameter,
`MapMethods`, a method-group handler, a controller with every route form,
two controllers under a base with a route, an area and actions),
`Lending.Cli` (a static `Main` in an assembly named `lendctl`) and
`Lending.Tests` (xUnit, NUnit and MSTest). The test program in
`adapters/csharp/tests` checks the golden file, two runs that agree byte for
byte, the schema, IDs that differ and resolve, sorted lists, named facts,
and the adapter's parts. `examples/lending-csharp` maps the fixture
through `acu`.

## Corpus

`corpus/csharp/TodoApi`: David Fowler's TodoApi
(`github.com/davidfowl/TodoApi`, MIT), pinned at commit `307a1ea` of 12
February 2026. It holds a minimal API with route groups, a backend for the
front end built on YARP, a Blazor client, an Aspire app host and xUnit
tests, in seven projects. `examples/todoapi` leaves out `Migrations/`,
code that Entity Framework's tools generate.

## Build and pins

1. `adapters/csharp/Dockerfile` builds the toolchain image: the pinned .NET
   SDK, plus Rust and Node from the main `Dockerfile`'s images, because
   `check.sh` builds `acu` and compares count snapshots. It restores the
   adapter's packages from the lock files into the image.
2. `adapters/csharp/pins` keeps the SDK version, the target framework and
   Roslyn's version in step across their files, and the Rust and Node
   images in step with the main `Dockerfile`.
3. `.github/workflows/adapter-csharp.yml` runs `check.sh` in that image
   through `adapter-reusable.yml`.
4. The release (the main `Dockerfile`, the archives) waits for a later
   issue, as issue #24 says.

## Limits

The help text and every run's notes list them; `docs/adapters/csharp.md`
repeats them.

## Risks

1. **Few resolved calls on code that leans on packages.** A project whose
   types come from packages (Entity Framework, a UI library) binds few
   calls. The notes give the numbers, and `references` lets a reader add
   assemblies.
2. **Project files that need MSBuild.** A property set under a condition,
   an import of a custom `.targets` file, or a central item list stays
   unread. The common SDK-style project reads well.
