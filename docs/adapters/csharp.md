# The C# adapter

This file holds the decisions and the limits of the C# adapter,
`adapters/csharp`. [`../adapters.md`](../adapters.md) holds what every
adapter shares: the protocol, the tests, and how to ship an adapter.
[`../plans/phase-6-csharp.md`](../plans/phase-6-csharp.md) records the
design and the answers to the open questions of issue #24.

## C# (done)

The C# adapter, `adapters/csharp`, runs on .NET 10 and reads code with
Roslyn (`Microsoft.CodeAnalysis.CSharp` 5.12), the C# compiler as a library.
It reads each project file as XML and builds one compilation per project in
memory, so it runs no MSBuild, no `dotnet restore` and no build, never runs
the code under analysis, and downloads nothing. Roslyn's semantic model
binds each name, so a call that binds gives an `exact` edge. Types from
NuGet packages stay unknown, because nothing restores them; the run's notes
name the packages and count the call sites that bound. On TodoApi the
counts sit in `examples/todoapi/counts.json`.

### Run it

1. Build it once:
   `dotnet build adapters/csharp/src/AcuAdapterCsharp.csproj -c Release`.
   The build writes `adapters/csharp/bin/acu-adapter-csharp.dll`, which `acu`
   runs with `dotnet` (`adapters/csharp/acu-adapter.json`).
2. The adapter needs the .NET 10 SDK at run time, not only the runtime: it
   reads the SDK's reference packs (`packs/Microsoft.NETCore.App.Ref` and,
   for a web project, `packs/Microsoft.AspNetCore.App.Ref`). Without them,
   the runtime's own assemblies stand in, and a note says so.
3. `adapters/csharp/Dockerfile` holds the pinned SDK, and
   `adapters/csharp/check.sh` runs every check in it:

   ```sh
   docker build -f adapters/csharp/Dockerfile -t acu-adapter-csharp .
   docker run --rm -v "$PWD:/workspace" -w /workspace acu-adapter-csharp \
     bash adapters/csharp/check.sh
   ```

   `UPDATE_GOLDEN=1` before `bash adapters/csharp/check.sh` rewrites the
   golden file; read the diff after.

### What it reads

1. Every `.cs` file under the root that `include` and `exclude` allow. It
   skips folders whose names start with a dot, `bin`, `obj` and
   `node_modules`. It follows no link to a folder, because the files behind
   the link would count twice or sit outside the root; a note names each
   link. A file or folder that the system refuses to read, such as a link
   whose target is gone, stays out, and a note names it.
2. Every `.csproj` under the root, and the nearest `Directory.Build.props`
   above each, inside the root. A `.cs` file belongs to the project in the
   deepest folder above it. Of several projects in one folder, the first by
   path that holds no tests takes the files, or the first by path when all
   hold tests; a note names the others, which get none. Files outside every
   project form one project named after the root folder. `Compile Remove`, and `Compile Include` with
   `EnableDefaultCompileItems` set to false, apply.
3. Properties and items without a `Condition`: `AssemblyName`,
   `OutputType`, `TargetFramework(s)`, `LangVersion`, `Nullable`,
   `ImplicitUsings`, `DefineConstants`, `Description`, `IsTestProject`, and
   the items `ProjectReference`, `PackageReference`, `FrameworkReference`,
   `Using` and `InternalsVisibleTo`. `$(Name)` takes the value of a
   property read before it.
4. The adapter writes what the SDK would generate: the global usings of
   `ImplicitUsings` (more for `Microsoft.NET.Sdk.Web` and
   `Microsoft.NET.Sdk.Worker`) and of `Using` items, the attribute of each
   `InternalsVisibleTo` item, and the preprocessor symbols of the target
   framework (`NET`, `NET8_0_OR_GREATER` and kin), `DEBUG` and `TRACE`.
   `Using` items count with `ImplicitUsings` off too, as in the SDK.
   A project also sees the projects behind the ones it references.
5. Razor files (`.razor`, `.cshtml`) stay out; a note counts them.
6. No `.sln` file: the projects under the root form the map.

The adapter takes two options in `atlas.yaml`:

```yaml
languages:
  - adapter: csharp
    root: ../server
    options:
      references: ["build/refs"]   # C#: assemblies to add: files, or folders of .dll files
      defineConstants: [FEATURE_X] # C#: more preprocessor symbols
```

`references` lets a reader add the assemblies of packages, such as the
output of an earlier build, so that calls into them bind. Paths start at
the root.

### Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A project | `cs:proj:<assembly>` | `package`, "project" ("folder" for loose files) |
| A namespace in a project: the unit | `cs:ns:<assembly>/<namespace>` | `namespace`, "namespace" or "global namespace" |
| A file | `cs:file:<path>` | `file`, "file" |

A namespace often spans several projects, so the unit names both. Its path
takes the deepest folder that holds every file of the namespace in that
project. A file sits in the unit of its first top-level declaration. A
project takes the doc of its `Description` property.

Several projects may share one assembly name, as `Api/Api.csproj` and
`Web/Api.csproj` do. The first one with code for the map, by path, keeps
the plain name. In the IDs of each other one, `<assembly>` gains
`@<project file>`: `cs:proj:Api@Web/Api.csproj` and
`cs:ns:Api@Web/Api.csproj/Shop`. An `InternalsVisibleTo` for the name
reaches every project that has it.

A symbol ID joins the namespace and the symbol's path:
`cs:Lending#Library.Borrow`, and `cs:<global>#Main` in the global
namespace. A second declaration of one path, such as an overload or a
generic type with another arity, gains `@<file>:<line>`; the first, in
project, file and line order, keeps the plain ID. When that `@<file>:<line>`
ID exists too, as for a third overload on one line, the ID gains `:<column>`,
counted from 1: `cs:Shop#Q.A@Q.cs:2:74`. A partial type makes one
symbol, and so does a partial method; the part with the doc comment gives
the location. A property's accessors and an event's accessors make no
symbols of their own.

### Symbols

| C# | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class", "static class", "exception" or "attribute" |
| `record` | `class` | "record" |
| `struct`, `record struct` | `struct` | "struct", "record struct" |
| `interface` | `interface` | "interface" |
| `enum` and its members | `enum`, `constant` | "enum", "enum member" |
| `delegate` | `type` | "delegate" |
| A method | `method` | "method", "extension method" or "finalizer" |
| An operator | `method` | "operator", "conversion operator" |
| A constructor | `constructor` | "constructor", "static constructor" or "primary constructor" |
| A property | `property` | "property", "positional property" (of a record) or "extension property" |
| An indexer | `property` | "indexer", named `this[]` |
| A field, `const` | `field`, `constant` | "field", "constant" |
| An event | `event` | "event" |
| Top-level statements | `function` | "top-level statements", named `Main` |

A member of a C# 14 `extension` block belongs to the class around the
block. `modifiers` lists the keywords as written on every part, sorted:
`public`, `internal`, `protected`, `private`, `static`, `async`,
`abstract`, `virtual`, `override`, `sealed`, `readonly`, `partial` and the
rest. `annotations` lists the attributes as written. `exported` holds when
the symbol and every type around it are neither private nor `file`-local.
`signature.text` gives the header as written, on one line. Base types and
interfaces outside the map go to `satisfies`.

### Docs

XML documentation comments (`///` and `/** */`) become the normal form,
with `format: "xmldoc"`:

1. `summary` gives the summary and the first blocks; `remarks` adds more.
   `para`, `list` (bullets, numbers, and tables as "term: description"
   items) and `code` become blocks.
2. `param`, `typeparam`, `returns`, `value`, `exception` (with the type's
   name), `example` (text and code) and `seealso` fill their fields.
3. `see cref` and `seealso cref` bind with the semantic model and become
   links to symbols of the map, or code spans for outside names.
   `see href` becomes a web link; `see langword`, `c` and `paramref` become
   code spans; `b` and `i` become emphasis.
4. `inheritdoc` copies the doc of the member that its `cref` names, else of
   the overridden or implemented member, else of the base type. A tag
   `inheritdoc` says where the text came from.
5. `[Obsolete]` sets `deprecated` to its message. A record's positional
   property takes the record's `param` text for it.

### Edges

| Edge | From | To |
| --- | --- | --- |
| `calls` | A method, constructor, accessor or the top-level statements | A method, constructor, operator, indexer or property that the code runs |
| `extends` | A class, or an interface | Its base class, or the interfaces it extends |
| `implements` | A class or struct | An interface of the map |
| `overrides` | A method, property or event | The member it overrides |
| `imports` | A unit | A unit whose symbols its code names |
| `param_type`, `return_type`, `field_type` | A callable, property, field or event | A type of the map in its signature or type |

1. A call that Roslyn binds counts as `exact`. A call whose overload
   resolution failed, with one candidate left, counts as `heuristic`; this
   happens when an argument's type comes from a package.
2. A call through an interface or a base class points at that member. The
   viewer follows `implements` and `overrides` edges to the code that can
   run.
3. A method group that the code names, such as a route handler passed as a
   `Delegate`, counts as a call: Roslyn's operation tree names its method.
   A local function and a lambda count for the method around them.
4. A property read or write counts as a call of the property, because an
   accessor runs code. An event's `+=` and `Invoke` make no edge.
5. `base(...)` and `this(...)` count as calls of the constructor, and a
   primary constructor's base call counts for the primary constructor.

### Tests

1. A project holds tests when it sets `IsTestProject`, references a
   package that holds or runs tests, or matches the request's `tests` globs.
   Files that match those globs hold tests in any project. These packages
   mark a test project: `Microsoft.NET.Test.Sdk`; `xunit`, `xunit.core`,
   `xunit.v3`, `xunit.v3.core`, `xunit.v3.aot`, `xunit.v3.core.aot`, and
   their `mtp-off`, `mtp-v1` and `mtp-v2` variants (the `aot` packages
   have no `mtp-v1`); `dotnet-xunit`, `xunit.runner.console`,
   `xunit.runner.devices`, `xunit.runner.msbuild`,
   `xunit.runner.visualstudio`, `xunit.v3.runner.console`,
   `xunit.v3.runner.inproc.console`, `xunit.v3.runner.inproc.console.aot`,
   `xunit.v3.runner.msbuild`; `NUnit`,
   `NUnit3TestAdapter`, `NUnitLite`; `MSTest`, `MSTest.TestFramework`,
   `MSTest.TestAdapter`. Every other package, such as `xunit.abstractions`
   or `NUnit.Analyzers`, marks none, so a library that only extends a test
   framework stays on the map as code.
2. A test method carries `[Fact]`, `[Theory]`, `[Test]`, `[TestCase]`,
   `[TestCaseSource]`, `[TestMethod]` or `[DataTestMethod]`. The adapter
   matches the attribute by name, so the frameworks need no restore.
3. Each symbol of the map that a test method names lists the test, by its
   full name as `dotnet test` writes it. Test code makes no symbols and no
   edges.

### Entry-point plugins

| Plugin | Finds | ID |
| --- | --- | --- |
| `aspnetcore` | Minimal APIs and MVC controllers | `http:<METHOD> <path>` |
| `csharp-main` | Top-level statements, else a static `Main` in a project that builds a program | `cli:<assembly>` |

1. **Minimal APIs.** `MapGet`, `MapPost`, `MapPut`, `MapDelete`,
   `MapPatch`, `Map` (method `ANY`) and `MapMethods` (one route per
   method) on an ASP.NET Core route builder, with a constant pattern. A call
   that binds to no method counts only when its receiver is a route builder:
   an `IEndpointRouteBuilder`, a `WebApplication` or a `RouteGroupBuilder`,
   by type or by name. Behind an unknown type, such as the result of a
   method of a package, the plugin follows a local to its value and a call
   to its receiver. There a `WebApplicationBuilder` counts too, so
   `builder.AddSomething().Build()` makes an application. A note counts the
   other such calls whose receiver has an unknown type, or a type with an
   unresolved base type or interface. The
   prefixes of `MapGroup` calls join in front; the plugin follows them
   through locals, fluent calls, and the callers of a method that takes
   the builder as a parameter, as `api.MapBooks()` passes `/api` into
   `MapBooks`. For a builder in a field or property, the plugin reads the
   initializer, the expression body and the assignments in the declaring
   type. When these give no single prefix, the route gets none, and a
   note counts it. The note also counts a route when the plugin cannot
   follow a value to a `WebApplication`: a constructor parameter, a
   method of the project, a `MapGroup` prefix that is no constant, or
   another expression. `MapMethods` reads constant strings and the
   members of `HttpMethods`; a note counts each list that holds anything
   else. A lambda makes an inline route of the registering method; a
   method group names its method as the handler.
2. **Controllers.** A public class with `[ApiController]` or
   `[Controller]`, a base named `Controller` or `ControllerBase`, or a name
   that ends in `Controller`. Each public instance method with `[HttpGet]`
   and kin, `[AcceptVerbs]` or `[Route]` makes a route under the class's
   `[Route]`; a method with only the class route answers `ANY`. As in MVC,
   `[Route]` and `[Area]` come from the nearest class of the base chain
   that has one, the actions of a base class on the map serve every
   controller under it, and an override without a route attribute takes
   those of the method it overrides. The tokens
   `[controller]`, `[action]` (without the suffix `Async`) and `[area]`
   take their values. A template that starts with `/` or `~/` ignores the
   class route. `[NonAction]` and `[NonController]` keep code off.

### Limits

The help text (`acu-adapter-csharp -help`) and the notes of every run list
them.

1. The adapter reads project files as XML and runs no MSBuild, no restore
   and no build; properties and items with a `Condition` stay unread, and
   so do imports of other `.props` and `.targets` files.
2. Package references stay unresolved: types from packages count as
   unknown, and calls into them make no edges; the option `references`
   adds assemblies by hand.
3. Source generators do not run, so code that they would add does not
   appear; a partial member without a body stays as declared.
4. Razor files (`.razor`, `.cshtml`) and the code that the Razor compiler
   makes from them do not appear.
5. A call through an interface or a base class points at that member; the
   viewer follows `implements` and `overrides` edges to the code that can
   run.
6. Calls in field and property initializers, attribute arguments and
   default values make no edges, and neither do implicit conversions,
   `foreach`, `await` and deconstruction.
7. A project with several target frameworks reads as its first one, with
   the reference assemblies of the .NET SDK that runs the adapter; an API
   that only an older framework holds stays unresolved.
8. A partial type has one location, from one of its parts; its members keep
   their own files.
9. A file that a project links from outside its folder, with `Compile
   Include`, does not join that project, so calls from the project into it
   make no edges; a note names each link.
