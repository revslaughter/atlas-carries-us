// Tests of the adapter's parts on their own: globs, routes, preprocessor
// symbols, doc sentences, flags and the plugin check. Small projects in a
// temporary folder test usings, links and files that cannot be read.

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
    private static void InProject(string project, string usings, Action<string> test)
    {
        var root = Path.Combine(Path.GetTempPath(), "acu-csharp-part-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(root, "Lib"));
        try
        {
            File.WriteAllText(Path.Combine(root, "Small.csproj"), project);
            File.WriteAllText(Path.Combine(root, "Lib", "Words.cs"), """
                namespace Tools;

                /// <summary>Counts words.</summary>
                public static class Words
                {
                    /// <summary>Returns the length of a text.</summary>
                    public static int Count(string s) => s.Length;
                }
                """);
            File.WriteAllText(Path.Combine(root, "Runner.cs"), usings + "\n" + """
                namespace App;

                /// <summary>Runs the count.</summary>
                public static class Runner
                {
                    /// <summary>Counts one text.</summary>
                    public static int Go() => Words.Count("a b");
                }
                """);
            test(root);
        }
        finally
        {
            Directory.Delete(root, true);
        }
    }

    /// <summary>Runs the adapter on a folder with no options.</summary>
    /// <param name="root">The folder, absolute.</param>
    private static Document Map(string root) => Extractor.Run(new Request { Protocol = 1, RepoRoot = root, Root = root });

    /// <summary>Checks that the call between the two files of the small project binds.</summary>
    /// <param name="doc">The project's map.</param>
    private static void CheckCall(Document doc) => Check.True(
        doc.Edges.Any(e => e.Kind == "calls" && e.From == "cs:App#Runner.Go" && e.To == "cs:Tools#Words.Count" && e.Confidence == "exact"),
        "the map holds the exact calls edge cs:App#Runner.Go -> cs:Tools#Words.Count");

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
