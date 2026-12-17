// Tests of the adapter's parts on their own: globs, routes, preprocessor
// symbols, doc sentences, flags and the plugin check.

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
    ];
}
