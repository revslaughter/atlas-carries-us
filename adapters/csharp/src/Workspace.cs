// Builds one Roslyn compilation per project, in memory: the project's files,
// the reference assemblies of the .NET SDK that runs the adapter, and the
// compilations of the projects it references. It runs no build and restores
// no package.

using System.Runtime.InteropServices;
using System.Text;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Text;

namespace Acu.Adapter.CSharp;

/// <summary>Holds the compilations of every project, and what the adapter could not resolve.</summary>
public sealed class Workspace
{
    /// <summary>The namespaces that <c>ImplicitUsings</c> adds to every project.</summary>
    private static readonly string[] BaseUsings = ["System", "System.Collections.Generic", "System.IO", "System.Linq", "System.Net.Http", "System.Threading", "System.Threading.Tasks"];

    /// <summary>The namespaces that <c>ImplicitUsings</c> adds to a web project.</summary>
    private static readonly string[] WebUsings = ["System.Net.Http.Json", "Microsoft.AspNetCore.Builder", "Microsoft.AspNetCore.Hosting", "Microsoft.AspNetCore.Http", "Microsoft.AspNetCore.Routing", "Microsoft.Extensions.Configuration", "Microsoft.Extensions.DependencyInjection", "Microsoft.Extensions.Hosting", "Microsoft.Extensions.Logging"];

    /// <summary>The namespaces that <c>ImplicitUsings</c> adds to a worker project.</summary>
    private static readonly string[] WorkerUsings = ["Microsoft.Extensions.Configuration", "Microsoft.Extensions.DependencyInjection", "Microsoft.Extensions.Hosting", "Microsoft.Extensions.Logging"];

    /// <summary>The projects, sorted by name.</summary>
    public List<Project> Projects { get; } = [];

    /// <summary>The compilation of each project.</summary>
    public Dictionary<Project, CSharpCompilation> Compilations { get; } = [];

    /// <summary>The syntax tree of each C# file, by its path relative to the root.</summary>
    public Dictionary<string, SyntaxTree> Trees { get; } = new(StringComparer.Ordinal);

    /// <summary>The project of each C# file, by its path relative to the root.</summary>
    public Dictionary<string, Project> FileProject { get; } = new(StringComparer.Ordinal);

    /// <summary>Project references that name no project under the root, as written paths.</summary>
    public SortedSet<string> MissingProjects { get; } = new(StringComparer.Ordinal);

    /// <summary>Reports whether the SDK's reference assemblies were found; else the runtime's own assemblies stand in.</summary>
    public bool ReferencePacks { get; private set; }

    /// <summary>Reports whether a web project found no ASP.NET Core assemblies.</summary>
    public bool MissingWeb { get; private set; }

    /// <summary>Builds the compilations of the projects that a search found.</summary>
    /// <param name="req">The request, for its root and options.</param>
    /// <param name="found">The projects and their files; a file that cannot be read moves from its project to the unreadable ones.</param>
    public static Workspace Build(Request req, ProjectFinder.Result found)
    {
        var ws = new Workspace();
        ws.Projects.AddRange(found.Projects);
        var core = ws.FrameworkReferences("Microsoft.NETCore.App");
        List<MetadataReference>? web = null;
        var extra = ExtraReferences(req);
        var byFile = ws.Projects.Where(p => p.RelFile.Length > 0)
            .ToDictionary(p => Path.GetFullPath(Path.Combine(req.Root, p.RelFile)), p => p, StringComparer.Ordinal);
        var defines = req.OptionList("defineConstants");

        // The projects that a project references, and those behind them, as the SDK passes them on.
        List<Project> Reached(Project p)
        {
            var reached = new List<Project> { p };
            for (var i = 0; i < reached.Count; i++)
            {
                foreach (var path in reached[i].ProjectRefs)
                {
                    if (!byFile.TryGetValue(path, out var dep))
                    {
                        ws.MissingProjects.Add(Path.GetRelativePath(req.Root, path).Replace('\\', '/'));
                    }
                    else if (!reached.Contains(dep))
                    {
                        reached.Add(dep);
                    }
                }
            }
            return reached.GetRange(1, reached.Count - 1);
        }

        var done = new HashSet<Project>();
        var busy = new HashSet<Project>();
        void Compile(Project p)
        {
            if (done.Contains(p) || !busy.Add(p))
            {
                return;
            }
            var refs = new List<MetadataReference>(core);
            if (p.IsWeb)
            {
                web ??= ws.FrameworkReferences("Microsoft.AspNetCore.App");
                if (web.Count == 0)
                {
                    ws.MissingWeb = true;
                }
                refs.AddRange(web);
            }
            refs.AddRange(extra);
            foreach (var dep in Reached(p))
            {
                Compile(dep);
                if (ws.Compilations.TryGetValue(dep, out var c))
                {
                    refs.Add(c.ToMetadataReference());
                }
            }
            var parse = ParseOptions(p, defines);
            var trees = new List<SyntaxTree>();
            foreach (var f in p.Files.ToList())
            {
                if (ReadSource(Path.Combine(req.Root, f)) is not { } text)
                {
                    p.Files.Remove(f);
                    found.Unreadable.Add(f);
                    continue;
                }
                var tree = CSharpSyntaxTree.ParseText(text, parse, Path.Combine(req.Root, f));
                trees.Add(tree);
                ws.Trees[f] = tree;
                ws.FileProject[f] = p;
            }
            var generated = Generated(p) + Friends(p, trees, ws.Projects);
            if (generated.Length > 0)
            {
                trees.Add(CSharpSyntaxTree.ParseText(generated, parse, Path.Combine(req.Root, p.RelDir, "obj", "acu.GlobalUsings.g.cs")));
            }
            var options = new CSharpCompilationOptions(p.IsExe ? OutputKind.ConsoleApplication : OutputKind.DynamicallyLinkedLibrary)
                .WithNullableContextOptions(Nullable(p.Prop("Nullable")))
                .WithAllowUnsafe(true)
                .WithConcurrentBuild(false);
            ws.Compilations[p] = CSharpCompilation.Create(p.Assembly, trees, refs, options);
            busy.Remove(p);
            done.Add(p);
        }
        foreach (var p in ws.Projects)
        {
            Compile(p);
        }
        return ws;
    }

    /// <summary>Reads a C# file, or returns null when the system refuses, as for a link whose target is gone.</summary>
    /// <param name="path">The file, absolute.</param>
    private static SourceText? ReadSource(string path)
    {
        try
        {
            return SourceText.From(File.ReadAllText(path), Encoding.UTF8);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    /// <summary>Returns the syntax tree's project-relative path, or null for a tree that the adapter made.</summary>
    /// <param name="tree">A tree of one of the compilations.</param>
    /// <param name="root">The absolute root.</param>
    public static string RelPath(SyntaxTree tree, string root) => Path.GetRelativePath(root, tree.FilePath).Replace('\\', '/');

    /// <summary>Writes the code that the SDK would generate: the global usings of <c>ImplicitUsings</c> and <c>Using</c> items, and <c>InternalsVisibleTo</c>.</summary>
    /// <remarks>Only the SDK's default namespaces depend on <c>ImplicitUsings</c>; the SDK writes a global using for every <c>Using</c> item whatever that property says.</remarks>
    /// <param name="p">The project.</param>
    private static string Generated(Project p)
    {
        var sb = new StringBuilder();
        var names = new List<string>();
        if (p.Flag("ImplicitUsings"))
        {
            names.AddRange(BaseUsings);
            if (p.Sdks.Contains("Microsoft.NET.Sdk.Web"))
            {
                names.AddRange(WebUsings);
            }
            else if (p.Sdks.Contains("Microsoft.NET.Sdk.Worker"))
            {
                names.AddRange(WorkerUsings);
            }
        }
        names.AddRange(p.Usings);
        foreach (var n in names.Distinct(StringComparer.Ordinal).Where(n => !p.UsingRemoves.Contains(n)))
        {
            sb.Append("global using global::").Append(n).Append(";\n");
        }
        foreach (var d in p.UsingDirectives)
        {
            sb.Append(d).Append('\n');
        }
        foreach (var a in p.InternalsVisibleTo)
        {
            sb.Append(VisibleTo(a));
        }
        return sb.ToString();
    }

    /// <summary>Writes an <c>InternalsVisibleTo</c> for each project whose assembly name the adapter changed, when the project shows its internals to the name that its project file gives.</summary>
    /// <param name="p">The project that shows its internals, by an item or by an attribute in its code.</param>
    /// <param name="trees">The project's syntax trees.</param>
    /// <param name="projects">Every project.</param>
    private static string Friends(Project p, List<SyntaxTree> trees, List<Project> projects)
    {
        var renamed = projects.Where(q => q.Assembly != q.Name).ToList();
        if (renamed.Count == 0)
        {
            return "";
        }
        var names = trees.SelectMany(t => ((CompilationUnitSyntax)t.GetRoot()).AttributeLists)
            .SelectMany(l => l.Attributes)
            .Where(a => a.Name.ToString().Split('.', ':')[^1] is "InternalsVisibleTo" or "InternalsVisibleToAttribute")
            .Select(a => (a.ArgumentList?.Arguments.FirstOrDefault()?.Expression as LiteralExpressionSyntax)?.Token.ValueText ?? "")
            .Concat(p.InternalsVisibleTo)
            .Select(n => n.Split(',')[0].Trim())
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
        return string.Concat(renamed.Where(q => names.Contains(q.Name)).Select(q => VisibleTo(q.Assembly)));
    }

    /// <summary>Writes one <c>InternalsVisibleTo</c> attribute.</summary>
    /// <param name="assembly">The assembly that may see the internals.</param>
    private static string VisibleTo(string assembly) =>
        "[assembly: global::System.Runtime.CompilerServices.InternalsVisibleTo(\"" + assembly.Replace("\"", "") + "\")]\n";

    /// <summary>Builds the parse options: the language version, the doc comments, and the preprocessor symbols of the target framework.</summary>
    /// <param name="p">The project.</param>
    /// <param name="defines">Extra symbols from the option <c>defineConstants</c>.</param>
    private static CSharpParseOptions ParseOptions(Project p, List<string> defines)
    {
        var lang = LanguageVersion.Preview;
        if (p.Prop("LangVersion") is { } lv && LanguageVersionFacts.TryParse(lv, out var parsed))
        {
            lang = parsed;
        }
        var symbols = new List<string> { "DEBUG", "TRACE" };
        var tfm = p.Prop("TargetFramework") ?? p.Prop("TargetFrameworks")?.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).FirstOrDefault();
        symbols.AddRange(FrameworkSymbols(tfm));
        if (p.Prop("DefineConstants") is { } dc)
        {
            symbols.AddRange(dc.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries));
        }
        symbols.AddRange(defines);
        return new CSharpParseOptions(lang, DocumentationMode.Parse, SourceCodeKind.Regular, symbols.Where(s => s.Length > 0 && !s.Contains('$')).Distinct(StringComparer.Ordinal));
    }

    /// <summary>Returns the preprocessor symbols that the SDK defines for a target framework, such as <c>NET</c> and <c>NET8_0_OR_GREATER</c>.</summary>
    /// <param name="tfm">The target framework moniker, such as <c>net8.0</c>; null gives none.</param>
    public static IEnumerable<string> FrameworkSymbols(string? tfm)
    {
        if (tfm is null)
        {
            yield break;
        }
        var m = System.Text.RegularExpressions.Regex.Match(tfm, @"^net(\d+)\.(\d+)");
        if (m.Success)
        {
            var major = int.Parse(m.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture);
            var minor = int.Parse(m.Groups[2].Value, System.Globalization.CultureInfo.InvariantCulture);
            yield return "NET";
            yield return "NETCOREAPP";
            yield return $"NET{major}_{minor}";
            for (var v = 5; v <= major; v++)
            {
                yield return $"NET{v}_0_OR_GREATER";
            }
            foreach (var old in new[] { "1_0", "1_1", "2_0", "2_1", "2_2", "3_0", "3_1" })
            {
                yield return $"NETCOREAPP{old}_OR_GREATER";
            }
            yield break;
        }
        m = System.Text.RegularExpressions.Regex.Match(tfm, @"^netstandard(\d+)\.(\d+)$");
        if (m.Success)
        {
            yield return "NETSTANDARD";
            yield return $"NETSTANDARD{m.Groups[1].Value}_{m.Groups[2].Value}";
        }
    }

    /// <summary>Maps the <c>Nullable</c> property to Roslyn's setting.</summary>
    /// <param name="value">The property's value, or null.</param>
    private static NullableContextOptions Nullable(string? value) => value?.ToLowerInvariant() switch
    {
        "enable" => NullableContextOptions.Enable,
        "warnings" => NullableContextOptions.Warnings,
        "annotations" => NullableContextOptions.Annotations,
        _ => NullableContextOptions.Disable,
    };

    /// <summary>Returns the reference assemblies of one shared framework: from the SDK's <c>packs</c> folder, else from the runtime's own folder.</summary>
    /// <param name="framework">The framework's name, such as <c>Microsoft.NETCore.App</c>.</param>
    private List<MetadataReference> FrameworkReferences(string framework)
    {
        var runtimeDir = RuntimeEnvironment.GetRuntimeDirectory();
        var dotnetRoot = Environment.GetEnvironmentVariable("DOTNET_ROOT") is { Length: > 0 } d && Directory.Exists(Path.Combine(d, "packs"))
            ? d
            : Path.GetFullPath(Path.Combine(runtimeDir, "..", "..", ".."));
        var want = Environment.Version.ToString();
        var pack = Path.Combine(dotnetRoot, "packs", framework + ".Ref");
        if (Directory.Exists(pack) && PickVersion(pack, want) is { } version)
        {
            var refDir = Directory.Exists(Path.Combine(pack, version, "ref"))
                ? Directory.GetDirectories(Path.Combine(pack, version, "ref")).OrderBy(x => x, StringComparer.Ordinal).LastOrDefault()
                : null;
            if (refDir is not null)
            {
                if (framework == "Microsoft.NETCore.App")
                {
                    ReferencePacks = true;
                }
                return Directory.GetFiles(refDir, "*.dll").OrderBy(x => x, StringComparer.Ordinal).Select(f => (MetadataReference)MetadataReference.CreateFromFile(f)).ToList();
            }
        }
        var shared = Path.Combine(dotnetRoot, "shared", framework);
        if (Directory.Exists(shared) && PickVersion(shared, want) is { } v2)
        {
            return Directory.GetFiles(Path.Combine(shared, v2), "*.dll")
                .Where(f => Path.GetFileName(f) is var n && (n.StartsWith("System.", StringComparison.Ordinal) || n.StartsWith("Microsoft.", StringComparison.Ordinal) || n is "mscorlib.dll" or "netstandard.dll"))
                .Where(IsManaged)
                .OrderBy(x => x, StringComparer.Ordinal)
                .Select(f => (MetadataReference)MetadataReference.CreateFromFile(f))
                .ToList();
        }
        return [];
    }

    /// <summary>Picks a version folder: the running runtime's own version when present, else the highest.</summary>
    /// <param name="dir">The folder that holds one folder per version.</param>
    /// <param name="want">The version to prefer.</param>
    private static string? PickVersion(string dir, string want)
    {
        var versions = Directory.GetDirectories(dir).Select(Path.GetFileName).OfType<string>().ToList();
        if (versions.Contains(want))
        {
            return want;
        }
        return versions
            .Select(v => (v, ok: System.Version.TryParse(v.Split('-')[0], out var parsed), parsed))
            .Where(x => x.ok)
            .OrderBy(x => x.parsed)
            .Select(x => x.v)
            .LastOrDefault();
    }

    /// <summary>Reports whether a file holds .NET metadata, so a native library never becomes a reference.</summary>
    /// <param name="path">The file.</param>
    private static bool IsManaged(string path)
    {
        try
        {
            using var s = File.OpenRead(path);
            using var pe = new System.Reflection.PortableExecutable.PEReader(s);
            return pe.HasMetadata;
        }
        catch (Exception e) when (e is BadImageFormatException or IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    /// <summary>Returns the assemblies that the option <c>references</c> names: files, or every <c>.dll</c> in a folder.</summary>
    /// <param name="req">The request.</param>
    private static List<MetadataReference> ExtraReferences(Request req)
    {
        var refs = new List<MetadataReference>();
        foreach (var r in req.OptionList("references"))
        {
            var path = Path.GetFullPath(Path.Combine(req.Root, r));
            if (Directory.Exists(path))
            {
                refs.AddRange(Directory.GetFiles(path, "*.dll").OrderBy(x => x, StringComparer.Ordinal).Where(IsManaged).Select(f => MetadataReference.CreateFromFile(f)));
            }
            else if (File.Exists(path))
            {
                refs.Add(MetadataReference.CreateFromFile(path));
            }
            else
            {
                throw new UsageException($"the option references names {r}, which does not exist; paths start at the root; fix the path in atlas.yaml");
            }
        }
        return refs;
    }
}
