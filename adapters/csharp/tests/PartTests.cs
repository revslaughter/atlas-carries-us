// Tests of the adapter's parts on their own: globs, routes, preprocessor
// symbols, doc sentences, flags and the plugin check. Small projects in a
// temporary folder test usings, links, files that cannot be read, projects
// that share a name, and inherited routes.

namespace Acu.Adapter.CSharp.Tests;

/// <summary>Checks the adapter's parts without the fixture.</summary>
public static class PartTests
{
    /// <summary>Lists the test cases of this class.</summary>
    public static IEnumerable<(string, Action)> Cases() =>
    [
        ("** spans folders and * stays inside one name", () =>
        {
            Check.True(Glob.Matches("src/obj/Debug/a.cs", ["**/obj/**"]), "**/obj/** matches a file under obj");
            Check.True(Glob.Matches("a.cs", ["**/*.cs"]), "**/*.cs matches a file at the top");
            Check.True(!Glob.Matches("src/a.cs", ["*.cs"]), "*.cs stays at the top");
            Check.True(Glob.Matches("tests/Unit", ["tests/**"]), "tests/** matches a folder under tests");
        }),
        ("routes join with one slash", () =>
        {
            Check.Equal("/api/books", Extraction.JoinRoute("/api/", "/books"), "the joined route");
            Check.Equal("/health", Extraction.JoinRoute("", "health"), "a route without a prefix");
        }),
        ("a target framework defines the SDK's symbols", () =>
        {
            var net8 = Workspace.FrameworkSymbols("net8.0").ToList();
            Check.True(net8.Contains("NET8_0_OR_GREATER") && net8.Contains("NET5_0_OR_GREATER"), "net8.0 defines NET8_0_OR_GREATER and NET5_0_OR_GREATER");
            Check.True(!net8.Contains("NET9_0_OR_GREATER"), "net8.0 does not define NET9_0_OR_GREATER");
            Check.True(Workspace.FrameworkSymbols("netstandard2.0").Contains("NETSTANDARD2_0"), "netstandard2.0 defines NETSTANDARD2_0");
        }),
        ("the first sentence skips abbreviations and code", () =>
        {
            Check.Equal("Lends a book, e.g. a novel.", DocReader.FirstSentence("Lends a book, e.g. a novel. Then more."), "the first sentence");
            Check.Equal("Calls `a.b` once.", DocReader.FirstSentence("Calls `a.b` once. Then more."), "the first sentence");
        }),
        ("an unknown flag or plugin names the next step", () =>
        {
            Check.Refuses(() => Flags.Parse(["--bogus"]), "see -help");
            Check.Refuses(() => Plugins.Check(new Request { EntryPoints = [new PluginRequest { Plugin = "rails" }] }), "aspnetcore or csharp-main");
        }),
        ("a request reads its options", () =>
        {
            var req = Request.Read("""{"protocol":1,"root":"/r","repoRoot":"/r","options":{"defineConstants":["FEATURE"]}}""");
            Check.Equal("FEATURE", string.Join(",", req.OptionList("defineConstants")), "the option defineConstants");
            Check.Refuses(() => Request.Read("""{"protocol":1,"options":{"references":[1]}}""").OptionList("references"), "must list strings");
        }),
        ("a Using item binds a call when ImplicitUsings is off", UsingWithoutImplicitUsings),
        ("a link to a folder adds no file and keeps the call edge", FolderLinkInsideRoot),
        ("a link to a folder above it does not loop", FolderLinkLoop),
        ("a C# file that cannot be read stays out, with a note", DanglingFileLink),
        ("two projects with one assembly name stay apart", SameAssemblyName),
        ("InternalsVisibleTo reaches each project of the name it gives", FriendsOfOneName),
        ("a call reaches a project behind a referenced project", TransitiveReference),
        ("one inherited route on two controllers gives one entry point", OneRouteTwice),
        ("a package that runs no test leaves a library on the map", TestPackageNames),
        ("a linked file is named in the limits and in a note", LinkedFiles),
        ("the storage type of an enum satisfies nothing", EnumStorageType),
        ("--out into a missing folder names the program and the next step", OutIntoMissingFolder),
        ("MapMethods reads HttpMethods and notes a list that it cannot read", MethodLists),
        ("a route builder in a field or property keeps its MapGroup prefix, or a note counts it", HeldBuilders),
        ("an unbound Map call on no route builder gives no entry point", UnboundMapElsewhere),
        ("an unbound Map call on a route builder keeps its entry point", UnboundMapOnBuilder),
        ("an application builder that passes through a package still makes routes", BuilderThroughPackage),
        ("a note counts a Map call on a class with an unresolved base or interface", UnresolvedBase),
        ("a route keeps the prefix of a MapGroup call on a receiver of unknown type", GroupOnUnknownType),
        ("overloads on one line get IDs of their own", OverloadsOnOneLine),
        ("a test project takes no file from the project that shares its folder", SharedFolder),
    ];

    /// <summary>Maps a project that turns <c>ImplicitUsings</c> off and lists a <c>Using</c> item, and checks that a call through that namespace binds.</summary>
    private static void UsingWithoutImplicitUsings() => InProject("""
        <Project Sdk="Microsoft.NET.Sdk">
          <PropertyGroup>
            <TargetFramework>net10.0</TargetFramework>
            <ImplicitUsings>disable</ImplicitUsings>
          </PropertyGroup>
          <ItemGroup>
            <Using Include="Tools" />
          </ItemGroup>
        </Project>
        """, "", root => CheckCall(Map(root)));

    /// <summary>Maps a project with a link from one folder to its neighbour, and checks that the linked files count once.</summary>
    private static void FolderLinkInsideRoot() => InProject(PlainProject, "using Tools;", root =>
    {
        Directory.CreateSymbolicLink(Path.Combine(root, "Shared"), "Lib");
        var doc = Map(root);
        CheckCall(doc);
        CheckFiles(doc);
        CheckNote(doc, "follows no link to a folder, so it left out what sits behind these: Shared.");
    });

    /// <summary>Maps a project with a link to the folder above it, and checks that the search ends and counts each file once.</summary>
    private static void FolderLinkLoop() => InProject(PlainProject, "using Tools;", root =>
    {
        Directory.CreateSymbolicLink(Path.Combine(root, "Lib", "Loop"), "..");
        var doc = Map(root);
        CheckCall(doc);
        CheckFiles(doc);
        CheckNote(doc, "so it left out what sits behind these: Lib/Loop.");
    });

    /// <summary>Maps a project with a C# file whose link has no target, and checks that the rest of the map stays.</summary>
    private static void DanglingFileLink() => InProject(PlainProject, "using Tools;", root =>
    {
        File.CreateSymbolicLink(Path.Combine(root, "Gone.cs"), "Missing.cs");
        var doc = Map(root);
        CheckCall(doc);
        CheckFiles(doc);
        CheckNote(doc, "could not read 1 file or folder and left them out of the map: Gone.cs.");
    });

    /// <summary>Maps two projects named <c>Api</c> that declare one type name, and checks that each keeps its unit, its symbols and its calls.</summary>
    private static void SameAssemblyName() => InFolder(root =>
    {
        foreach (var (dir, member) in new[] { ("Api", "Alpha"), ("Web", "Beta") })
        {
            Write(root, dir + "/Api.csproj", PlainProject);
            Write(root, dir + "/Thing.cs", $$"""
                namespace Shop;

                /// <summary>Holds one member.</summary>
                public static class Thing
                {
                    /// <summary>Returns one.</summary>
                    public static int {{member}}() => 1;
                }

                /// <summary>Calls the member.</summary>
                public static class {{dir}}Run
                {
                    /// <summary>Runs it.</summary>
                    public static int Go() => Thing.{{member}}();
                }
                """);
        }
        var doc = Map(root);
        Check.Equal(
            "cs:ns:Api/Shop cs:ns:Api@Web/Api.csproj/Shop cs:proj:Api cs:proj:Api@Web/Api.csproj",
            string.Join(" ", doc.Containers.Where(c => c.Kind != "file").Select(c => c.Id).Order(StringComparer.Ordinal)),
            "the projects and units on the map");
        const string second = "cs:Shop#Thing@Web/Thing.cs:4";
        Check.Equal("cs:file:Api/Thing.cs", doc.Symbols.Single(s => s.Id == "cs:Shop#Thing").Parent, "the parent of the first Thing");
        Check.Equal("cs:file:Web/Thing.cs", doc.Symbols.Single(s => s.Id == second).Parent, "the parent of the second Thing");
        Check.Equal(second, doc.Symbols.Single(s => s.Name == "Beta").Parent, "the parent of Beta");
        CheckExactCall(doc, "cs:Shop#ApiRun.Go", "cs:Shop#Thing.Alpha");
        CheckExactCall(doc, "cs:Shop#WebRun.Go", doc.Symbols.Single(s => s.Name == "Beta").Id);
    });

    /// <summary>Maps a library that shows its internals to <c>Api</c>, by an item or by an attribute, and two projects of that name that call an overloaded internal method.</summary>
    private static void FriendsOfOneName()
    {
        const string attribute = "[assembly: System.Runtime.CompilerServices.InternalsVisibleTo(\"Api\")]\n";
        const string item = "<ItemGroup><InternalsVisibleTo Include=\"Api\" /></ItemGroup></Project>";
        foreach (var (project, prefix) in new[] { (PlainProject.Replace("</Project>", item), ""), (PlainProject, attribute) })
        {
            InFolder(root =>
            {
                Write(root, "Lib/Lib.csproj", project);
                Write(root, "Lib/Words.cs", prefix + """
                    namespace Tools;

                    internal static class Words
                    {
                        internal static int Count(string s) => s.Length;
                        internal static int Count(int n) => n;
                    }
                    """);
                foreach (var dir in new[] { "One", "Two" })
                {
                    Write(root, dir + "/Api.csproj", PlainProject.Replace("</Project>", "<ItemGroup><ProjectReference Include=\"../Lib/Lib.csproj\" /></ItemGroup></Project>"));
                    Write(root, dir + "/Runner.cs", $$"""
                        namespace App;

                        public static class {{dir}}
                        {
                            public static int Go() => Tools.Words.Count("a b");
                        }
                        """);
                }
                var doc = Map(root);
                CheckExactCall(doc, "cs:App#One.Go", "cs:Tools#Words.Count");
                CheckExactCall(doc, "cs:App#Two.Go", "cs:Tools#Words.Count");
            });
        }
    }

    /// <summary>Maps three projects in a row of references, and checks that the first calls into the last, as the SDK allows.</summary>
    private static void TransitiveReference() => InFolder(root =>
    {
        foreach (var (name, next) in new[] { ("One", "Two"), ("Two", "Three"), ("Three", "One") })
        {
            // The last reference closes a loop, which the adapter must survive.
            Write(root, $"{name}/{name}.csproj", PlainProject.Replace("</Project>", $"<ItemGroup><ProjectReference Include=\"../{next}/{next}.csproj\" /></ItemGroup></Project>"));
        }
        Write(root, "One/Runner.cs", "namespace App; public static class Runner { public static int Go() => Tools.Words.Count(1); }");
        Write(root, "Two/Empty.cs", "namespace Between; public static class Empty;");
        Write(root, "Three/Words.cs", "namespace Tools; public static class Words { public static int Count(int n) => n; }");
        CheckCall(Map(root));
    });

    /// <summary>Maps a base controller whose action has a rooted route, and three controllers under it, and checks that the route appears once.</summary>
    private static void OneRouteTwice() => InFolder(root =>
    {
        Write(root, "Web.csproj", PlainProject.Replace("Microsoft.NET.Sdk", "Microsoft.NET.Sdk.Web"));
        Write(root, "Controllers.cs", """
            using Microsoft.AspNetCore.Mvc;

            namespace Web;

            public abstract class Base<T> : ControllerBase
            {
                [HttpGet("/health")]
                public string Health() => "ok";
            }

            public class AController : Base<int>;
            public class BController : Base<int>;
            public class CController : Base<string>;
            """);
        var doc = Map(root, "aspnetcore");
        Check.Equal("http:GET /health", string.Join(" ", (doc.EntryPoints ?? []).Select(e => e.Id)), "the entry points");
        Check.Equal("cs:Web#Base.Health", doc.EntryPoints![0].Handler, "the handler of /health");
    });

    /// <summary>Maps libraries that reference one package each, and checks which of them count as tests.</summary>
    private static void TestPackageNames() => InFolder(root =>
    {
        foreach (var (name, package) in new[] { ("Abstractions", "xunit.abstractions"), ("Analyzers", "NUnit.Analyzers"), ("Runner", "xunit.runner.visualstudio"), ("Adapter", "NUnit3TestAdapter"), ("Core", "xunit.core"), ("CoreV3", "xunit.v3.core"), ("Mtp", "xunit.v3.core.mtp-v2"), ("Extensibility", "xunit.v3.extensibility.core") })
        {
            Write(root, $"{name}/{name}.csproj", PlainProject.Replace("</Project>", $"<ItemGroup><PackageReference Include=\"{package}\" /></ItemGroup></Project>"));
            Write(root, $"{name}/Code.cs", $"namespace {name}; public static class Code {{ public static int One() => 1; }}");
        }
        var doc = Map(root);
        Check.Equal(
            "cs:proj:Abstractions cs:proj:Analyzers cs:proj:Extensibility",
            string.Join(" ", doc.Containers.Where(c => c.Kind == "package").Select(c => c.Id).Order(StringComparer.Ordinal)),
            "the projects on the map as code");
        CheckNote(doc, "These projects hold tests, which the map shows as the tests of the code they use: Adapter, Core, CoreV3, Mtp, Runner.");
    });

    /// <summary>Maps a project that links a file and a glob from outside its folder, and checks the limit and the note.</summary>
    private static void LinkedFiles() => InFolder(root =>
    {
        const string links = "<ItemGroup><Compile Include=\"..\\Shared\\X.cs\" /><Compile Include=\"../Shared/*.cs\" /><Compile Include=\"Own.cs\" /></ItemGroup></Project>";
        Write(root, "Api/Api.csproj", PlainProject.Replace("</Project>", links));
        Write(root, "Api/Own.cs", "namespace App; public static class Own { public static int Go() => Tools.X.One(); }");
        Write(root, "Shared/X.cs", "namespace Tools; public static class X { public static int One() => 1; }");
        var doc = Map(root);
        CheckNote(doc, "These linked files do not join the project that links them: Api links ../Shared/*.cs, Api links ../Shared/X.cs.");
        CheckNote(doc, "A file that a project links from outside its folder");
    });

    /// <summary>Maps an enum with a storage type, and checks that it lists nothing under <c>satisfies</c>.</summary>
    private static void EnumStorageType() => InFolder(root =>
    {
        Write(root, "Small.csproj", PlainProject);
        Write(root, "Shade.cs", "namespace App; public enum Shade : byte { Dark }");
        var shade = Map(root).Symbols.Single(s => s.Id == "cs:App#Shade");
        Check.True(shade.Satisfies is null, "the enum lists nothing under satisfies");
    });

    /// <summary>Runs the program with <c>--out</c> in a folder that does not exist, and checks its one message.</summary>
    private static void OutIntoMissingFolder() => InFolder(root =>
    {
        Write(root, "Small.csproj", PlainProject);
        var before = Console.Error;
        var error = new StringWriter { NewLine = "\n" };
        int code;
        Console.SetError(error);
        try
        {
            code = Program.Main(["--root", root, "--out", Path.Combine(root, "missing", "map.json")]);
        }
        finally
        {
            Console.SetError(before);
        }
        var text = error.ToString().TrimEnd('\n');
        Check.True(code != 0, "the exit code reports a failure");
        Check.True(text.StartsWith("acu-adapter-csharp: cannot write ", StringComparison.Ordinal), "the message starts with the program's name: " + text);
        Check.True(text.Contains("create its folder", StringComparison.Ordinal) && !text.Contains('\n'), "one line names the next step: " + text);
    });

    /// <summary>Maps routes whose method lists use <c>HttpMethods</c>, constants and a variable.</summary>
    private static void MethodLists() => InWebProject("""
        var app = WebApplication.CreateBuilder(args).Build();
        var verbs = new[] { "PUT" };
        const string Post = "post";
        app.MapMethods("/a", new[] { HttpMethods.Get, Post }, () => "a");
        app.MapMethods("/b", verbs, () => "b");
        app.MapMethods("/c", [HttpMethods.Head, verbs[0]], () => "c");
        """, doc =>
    {
        Check.Equal("http:GET /a http:HEAD /c http:POST /a", Routes(doc), "the entry points");
        CheckNote(doc, "2 MapMethods calls list HTTP methods that the adapter cannot read");
    });

    /// <summary>Maps routes on builders that fields and properties hold.</summary>
    private static void HeldBuilders() => InWebProject("""
        var app = WebApplication.CreateBuilder(args).Build();
        new Held(app).Add();
        Shared.Api = app.MapGroup("/lost");
        Shared.Api.MapGet("/d", () => "d");
        new Injected(app.MapGroup("/injected")).Add();
        new Primary(app.MapGroup("/primary")).Add();
        new Made(app).Add();
        new Chosen(app, args.Length > 0).Add();

        public class Chosen
        {
            private readonly RouteGroupBuilder api;

            public Chosen(WebApplication app, bool old)
            {
                api = app.MapGroup("/v1");
                if (old)
                {
                    api = app.Environment.ContentRootPath == null ? app.MapGroup("/a") : app.MapGroup("/b");
                }
            }

            public void Add() => api.MapGet("/t", () => "t");
        }

        public class Injected
        {
            private readonly IEndpointRouteBuilder routes;
            private readonly IEndpointRouteBuilder guarded;

            public Injected(IEndpointRouteBuilder given)
            {
                routes = given;
                guarded = given ?? throw new System.ArgumentNullException(nameof(given));
            }

            public void Add()
            {
                routes.MapGet("/e", () => "e");
                guarded.MapGet("/f", () => "f");
            }
        }

        public class Primary(RouteGroupBuilder group)
        {
            private readonly RouteGroupBuilder held = group;

            public void Add() => held.MapGet("/g", () => "g");
        }

        public class Made(WebApplication app)
        {
            private readonly RouteGroupBuilder direct = Groups.Make(app);
            private readonly RouteGroupBuilder extended = app.Extend();
            private readonly RouteGroupBuilder computed = app.MapGroup(string.Concat("/", "h"));
            private readonly IEndpointRouteBuilder built = WebApplication.CreateBuilder().Build();

            public void Add()
            {
                direct.MapGet("/h", () => "h");
                extended.MapGet("/i", () => "i");
                computed.MapGet("/j", () => "j");
                built.MapGet("/k", () => "k");
            }
        }

        public static class Groups
        {
            public static RouteGroupBuilder Make(WebApplication app) => app.MapGroup("/made");

            public static RouteGroupBuilder Extend(this WebApplication app) => app.MapGroup("/extended");
        }

        public class Held
        {
            private readonly RouteGroupBuilder field;
            private RouteGroupBuilder Property { get; } = null!;
            private readonly IEndpointRouteBuilder plain;

            public Held(WebApplication app)
            {
                plain = app;
                field = default(RouteGroupBuilder)!;
                field = app.MapGroup("/field");
                Property = app.MapGroup("/property");
            }

            public void Add()
            {
                field.MapGet("/a", () => "a");
                this.Property.MapGet("/b", () => "b");
                plain.MapGet("/c", () => "c");
            }
        }

        public static class Shared
        {
            public static RouteGroupBuilder Api = null!;
        }
        """, doc =>
    {
        Check.Equal("http:GET /c http:GET /d http:GET /e http:GET /f http:GET /field/a http:GET /g http:GET /h http:GET /i http:GET /j http:GET /k http:GET /property/b http:GET /t", Routes(doc), "the entry points");
        CheckNote(doc, "8 route calls use a route builder from a field or property that the adapter cannot follow");
    });

    /// <summary>Maps a web project that calls Serilog's <c>Map</c> with no restored package, and checks that it makes no route.</summary>
    private static void UnboundMapElsewhere() => InWebProject("""
        var builder = WebApplication.CreateBuilder(args);
        builder.Host.UseSerilog((context, config) => config.WriteTo.Map("SourceContext", "Other", (name, to) => to.Console()));
        builder.Host.UseSerilog((context, config) => config.Enrich.FromLogContext().WriteTo.Map("SourceContext", "Other", (name, to) => to.Console()));
        builder.Build().Logger.Map("Name", "Other");
        """, doc =>
    {
        Check.Equal("", Routes(doc), "the entry points");
        CheckNote(doc, "2 Map* calls bind to no method, on a receiver that the adapter cannot tell is a route builder");
    });

    /// <summary>Maps minimal API routes that bind to nothing without the package that they need, on route builders.</summary>
    private static void UnboundMapOnBuilder() => InWebProject("""
        var app = WebApplication.CreateBuilder(args).Build();
        app.MapGet("/bound", () => "a");
        var api = app.NewVersionedApi("Books").MapGroup("/api").HasApiVersion(1.0);
        api.MapGet("/books", () => "b");
        app.NewVersionedApi().MapPost("/direct", () => "c");
        app.MapGroup("/v").WithSomething().MapDelete("/chain", () => "d");
        """, doc => Check.Equal(
            "http:DELETE /v/chain http:GET /api/books http:GET /bound http:POST /direct",
            Routes(doc), "the entry points"));

    /// <summary>Maps routes on an application whose builder passes through a method of a package that is not restored.</summary>
    private static void BuilderThroughPackage() => InWebProject("""
        var direct = WebApplication.CreateBuilder(args).AddPkg().Build();
        direct.MapGet("/a", () => "a");
        var builder = WebApplication.CreateBuilder(args);
        var app = builder.AddPkg().Build();
        app.MapGet("/b", () => "b");
        var g = app.MapGroup("/g");
        g.MapGet("/c", () => "c");
        """, doc => Check.Equal(
            "http:GET /a http:GET /b http:GET /g/c",
            Routes(doc), "the entry points"));

    /// <summary>Maps calls on classes whose base type or interface is unresolved, and checks that a note counts them.</summary>
    private static void UnresolvedBase() => InWebProject("""
        var mine = new MyBuilder();
        mine.MapGet("/d", () => "d");

        public class MyBuilder : PackageRouteBuilder { }

        public class Versioned : IVersionedEndpointRouteBuilder
        {
            public void Add() => this.MapGet("/v", () => "v");
        }

        public class Second : object, System.IDisposable, IPackageRoutes
        {
            public void Dispose() { }

            public void Add() => this.MapGet("/s", () => "s");
        }

        public class Child : MyBuilder
        {
            public void Add() => this.MapGet("/child", () => "child");
        }

        public static class Generic
        {
            public static void Add<T>(T routes) where T : IPackageRoutes => routes.MapGet("/t", () => "t");
        }
        """, doc =>
    {
        Check.Equal("", Routes(doc), "the entry points");
        CheckNote(doc, "5 Map* calls bind to no method, on a receiver that the adapter cannot tell is a route builder");
    });

    /// <summary>Maps routes on groups that come from a parameter whose type lives in a package that is not restored.</summary>
    private static void GroupOnUnknownType() => InWebProject("""
        WebApplication.CreateBuilder(args).Build().NewVersionedApi().MapV1();

        public static class Api
        {
            public static void MapV1(this IVersionedEndpointRouteBuilder v)
            {
                var g = v.MapGroup("/var");
                g.MapGet("/local", () => "a");
                RouteGroupBuilder api = v.MapGroup("/api");
                api.MapGet("/typed", () => "b");
                MapBooks(v.MapGroup("/arg"));
            }

            private static void MapBooks(RouteGroupBuilder g) => g.MapGet("/books", () => "c");
        }
        """, doc => Check.Equal(
            "http:GET /api/typed http:GET /arg/books http:GET /var/local",
            Routes(doc), "the entry points"));

    /// <summary>Maps three overloads on one line, and checks that each has an ID of its own, and that the first two keep theirs.</summary>
    private static void OverloadsOnOneLine() => InFolder(root =>
    {
        Write(root, "Small.csproj", PlainProject);
        Write(root, "Q.cs", "namespace App;\npublic static class Q { static void A(int x){} static void A(string x){} static void A(bool x){} }\n");
        Check.Equal(
            "cs:App#Q.A cs:App#Q.A@Q.cs:2 cs:App#Q.A@Q.cs:2:74",
            string.Join(" ", Map(root).Symbols.Where(s => s.Name == "A").Select(s => s.Id).Order(StringComparer.Ordinal)),
            "the IDs of the overloads");
    });

    /// <summary>Maps a project and its test project in one folder, and checks that the project keeps the files and a note names the other.</summary>
    private static void SharedFolder() => InFolder(root =>
    {
        Write(root, "App.csproj", PlainProject);
        Write(root, "App.Tests.csproj", PlainProject.Replace("</Project>", "<ItemGroup><PackageReference Include=\"xunit\" /></ItemGroup></Project>"));
        Write(root, "Code.cs", "namespace App; public static class Code { public static int One() => 1; }");
        var doc = Map(root);
        Check.Equal("cs:proj:App", doc.Containers.Single(c => c.Kind == "package").Id, "the project on the map as code");
        Check.True(doc.Symbols.Any(s => s.Id == "cs:App#Code.One"), "the map holds Code.One");
        CheckNote(doc, "another project in their folder takes the files: App.Tests.csproj.");
    });

    /// <summary>Returns the IDs of a map's entry points, in their order.</summary>
    /// <param name="doc">The map.</param>
    private static string Routes(Document doc) => string.Join(" ", (doc.EntryPoints ?? []).Select(e => e.Id));

    /// <summary>Maps a web project of one file with the <c>aspnetcore</c> plugin and runs a test on the map.</summary>
    /// <param name="code">The top-level statements and the types of <c>Program.cs</c>.</param>
    /// <param name="test">The test; it takes the map.</param>
    private static void InWebProject(string code, Action<Document> test) => InFolder(root =>
    {
        Write(root, "Web.csproj", PlainProject
            .Replace("Microsoft.NET.Sdk", "Microsoft.NET.Sdk.Web")
            .Replace("</PropertyGroup>", "<ImplicitUsings>enable</ImplicitUsings></PropertyGroup>"));
        Write(root, "Program.cs", code);
        test(Map(root, "aspnetcore"));
    });

    /// <summary>A project file with no settings of its own.</summary>
    private const string PlainProject = """
        <Project Sdk="Microsoft.NET.Sdk">
          <PropertyGroup>
            <TargetFramework>net10.0</TargetFramework>
          </PropertyGroup>
        </Project>
        """;

    /// <summary>Writes a small project to a temporary folder, runs a test on it, and removes the folder.</summary>
    /// <remarks><c>Runner.Go</c> in <c>Runner.cs</c> calls <c>Words.Count</c> in <c>Lib/Words.cs</c>.</remarks>
    /// <param name="project">The text of the project file.</param>
    /// <param name="usings">The <c>using</c> directives at the top of <c>Runner.cs</c>.</param>
    /// <param name="test">The test; it takes the folder.</param>
    private static void InProject(string project, string usings, Action<string> test) => InFolder(root =>
    {
        Write(root, "Small.csproj", project);
        Write(root, "Lib/Words.cs", """
            namespace Tools;

            /// <summary>Counts words.</summary>
            public static class Words
            {
                /// <summary>Returns the length of a text.</summary>
                public static int Count(string s) => s.Length;
            }
            """);
        Write(root, "Runner.cs", usings + "\n" + """
            namespace App;

            /// <summary>Runs the count.</summary>
            public static class Runner
            {
                /// <summary>Counts one text.</summary>
                public static int Go() => Words.Count("a b");
            }
            """);
        test(root);
    });

    /// <summary>Makes a temporary folder, runs a test in it, and removes the folder.</summary>
    /// <param name="test">The test; it takes the folder.</param>
    private static void InFolder(Action<string> test)
    {
        var root = Path.Combine(Path.GetTempPath(), "acu-csharp-part-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            test(root);
        }
        finally
        {
            Directory.Delete(root, true);
        }
    }

    /// <summary>Writes a file, and the folders above it.</summary>
    /// <param name="root">The folder of the test, absolute.</param>
    /// <param name="rel">The file, relative to the folder.</param>
    /// <param name="text">The file's text.</param>
    private static void Write(string root, string rel, string text)
    {
        var path = Path.Combine(root, rel);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, text);
    }

    /// <summary>Runs the adapter on a folder with no options.</summary>
    /// <param name="root">The folder, absolute.</param>
    /// <param name="plugins">The entry-point plugins to run.</param>
    private static Document Map(string root, params string[] plugins) => Extractor.Run(new Request
    {
        Protocol = 1,
        RepoRoot = root,
        Root = root,
        EntryPoints = plugins.Select(p => new PluginRequest { Plugin = p }).ToList(),
    });

    /// <summary>Checks that the call between the two files of the small project binds.</summary>
    /// <param name="doc">The project's map.</param>
    private static void CheckCall(Document doc) => CheckExactCall(doc, "cs:App#Runner.Go", "cs:Tools#Words.Count");

    /// <summary>Checks that the map holds one exact <c>calls</c> edge.</summary>
    /// <param name="doc">The map.</param>
    /// <param name="from">The caller's ID.</param>
    /// <param name="to">The ID of the method that it calls.</param>
    private static void CheckExactCall(Document doc, string from, string to) => Check.True(
        doc.Edges.Any(e => e.Kind == "calls" && e.From == from && e.To == to && e.Confidence == "exact"),
        $"the map holds the exact calls edge {from} -> {to}");

    /// <summary>Checks that the map holds the two files of the small project, each once, and no other.</summary>
    /// <param name="doc">The project's map.</param>
    private static void CheckFiles(Document doc) => Check.Equal(
        "cs:file:Lib/Words.cs cs:file:Runner.cs",
        string.Join(" ", doc.Containers.Where(c => c.Kind == "file").Select(c => c.Id).Order(StringComparer.Ordinal)),
        "the files on the map");

    /// <summary>Checks that a note of the run holds a text.</summary>
    /// <param name="doc">The map.</param>
    /// <param name="text">The text to find.</param>
    private static void CheckNote(Document doc, string text) => Check.True(
        doc.Meta.Adapters[0].Notes!.Any(n => n.Contains(text, StringComparison.Ordinal)),
        "a note says: " + text);
}
