// Finds the projects under the root and reads their project files as XML,
// without MSBuild: properties, references, usings and the files of each.

using System.Xml.Linq;

namespace Acu.Adapter.CSharp;

/// <summary>Describes one C# project: its settings, references and files.</summary>
public sealed class Project
{
    /// <summary>The assembly's name, which names the project on the map.</summary>
    public string Name { get; set; } = "";

    /// <summary>The name that the project's IDs hold: <see cref="Name"/>, with <c>@</c> and the project file on a second project of one name.</summary>
    public string Id { get; set; } = "";

    /// <summary>The name of the project's compilation: <see cref="Name"/>, with <c>~</c> and a number on a second project of one name. Two compilations of one name would count as one assembly.</summary>
    public string Assembly { get; set; } = "";

    /// <summary>The project's folder, relative to the root; empty for the root itself.</summary>
    public string RelDir { get; set; } = "";

    /// <summary>The project file, relative to the root; empty for a project without one.</summary>
    public string RelFile { get; set; } = "";

    /// <summary>The project's SDKs, such as <c>Microsoft.NET.Sdk.Web</c>.</summary>
    public List<string> Sdks { get; } = [];

    /// <summary>The properties without a condition, last value first read last.</summary>
    public Dictionary<string, string> Props { get; } = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>The namespaces of <c>Using</c> items.</summary>
    public List<string> Usings { get; } = [];

    /// <summary>The <c>Using</c> items with <c>Static</c> or <c>Alias</c>, as directives.</summary>
    public List<string> UsingDirectives { get; } = [];

    /// <summary>The namespaces of <c>Using Remove</c> items.</summary>
    public HashSet<string> UsingRemoves { get; } = new(StringComparer.Ordinal);

    /// <summary>The referenced project files, as absolute paths.</summary>
    public List<string> ProjectRefs { get; } = [];

    /// <summary>The names of the referenced packages.</summary>
    public List<string> Packages { get; } = [];

    /// <summary>The names of the referenced shared frameworks.</summary>
    public List<string> Frameworks { get; } = [];

    /// <summary>The assemblies that <c>InternalsVisibleTo</c> items name.</summary>
    public List<string> InternalsVisibleTo { get; } = [];

    /// <summary>The <c>Compile Include</c> globs, relative to the project's folder.</summary>
    public List<string> CompileIncludes { get; } = [];

    /// <summary>The <c>Compile Remove</c> globs, relative to the project's folder.</summary>
    public List<string> CompileRemoves { get; } = [];

    /// <summary>True when the project holds tests: its code makes tests, not map.</summary>
    public bool IsTest { get; set; }

    /// <summary>The project's C# files, relative to the root, sorted.</summary>
    public List<string> Files { get; } = [];

    /// <summary>Reports whether the project builds a program rather than a library.</summary>
    public bool IsExe =>
        Prop("OutputType") is { } t
            ? t.Equals("Exe", StringComparison.OrdinalIgnoreCase) || t.Equals("WinExe", StringComparison.OrdinalIgnoreCase)
            : Sdks.Any(s => s is "Microsoft.NET.Sdk.Web" or "Microsoft.NET.Sdk.Worker" or "Aspire.AppHost.Sdk");

    /// <summary>Reports whether the project uses the ASP.NET Core shared framework.</summary>
    public bool IsWeb =>
        Sdks.Any(s => s is "Microsoft.NET.Sdk.Web" or "Microsoft.NET.Sdk.Razor" or "Microsoft.NET.Sdk.BlazorWebAssembly")
        || Frameworks.Contains("Microsoft.AspNetCore.App", StringComparer.OrdinalIgnoreCase);

    /// <summary>Returns the <c>Compile Include</c> globs that reach outside the project's folder: the linked files, which the adapter does not compile into the project.</summary>
    /// <param name="root">The absolute root.</param>
    public IEnumerable<string> LinkedIncludes(string root)
    {
        var dir = Path.GetFullPath(Path.Combine(root, RelDir));
        return CompileIncludes
            .Where(g => !Path.GetFullPath(Path.Combine(dir, g)).StartsWith(Path.TrimEndingDirectorySeparator(dir) + Path.DirectorySeparatorChar, StringComparison.Ordinal))
            .Distinct(StringComparer.Ordinal)
            .Order(StringComparer.Ordinal);
    }

    /// <summary>Returns a property's value, or null when the project sets none.</summary>
    /// <param name="name">The property's name, in any case.</param>
    public string? Prop(string name) => Props.TryGetValue(name, out var v) && v.Length > 0 ? v : null;

    /// <summary>Reports whether a property holds <c>true</c> or <c>enable</c>.</summary>
    /// <param name="name">The property's name.</param>
    public bool Flag(string name) => Prop(name) is { } v && (v.Equals("true", StringComparison.OrdinalIgnoreCase) || v.Equals("enable", StringComparison.OrdinalIgnoreCase));
}

/// <summary>Finds the projects under a root and gives each its files.</summary>
public static class ProjectFinder
{
    /// <summary>Folders that hold build output or tools, never source.</summary>
    private static readonly HashSet<string> SkipDirs = new(StringComparer.OrdinalIgnoreCase) { "bin", "obj", "node_modules" };

    /// <summary>The packages whose reference marks a test project: the ones that hold or run the tests. Other packages of a test framework, such as analyzers and abstractions, mark none.</summary>
    private static readonly HashSet<string> TestPackages = new(StringComparer.OrdinalIgnoreCase)
    {
        "Microsoft.NET.Test.Sdk",
        "xunit", "xunit.core", "xunit.v3", "xunit.v3.mtp-off", "xunit.v3.mtp-v1", "xunit.v3.mtp-v2",
        "xunit.v3.core", "xunit.v3.core.mtp-off", "xunit.v3.core.mtp-v1", "xunit.v3.core.mtp-v2",
        "xunit.v3.aot", "xunit.v3.aot.mtp-off", "xunit.v3.aot.mtp-v2",
        "xunit.v3.core.aot", "xunit.v3.core.aot.mtp-off", "xunit.v3.core.aot.mtp-v2",
        "dotnet-xunit", "xunit.runner.console", "xunit.runner.devices", "xunit.runner.msbuild", "xunit.runner.visualstudio",
        "xunit.v3.runner.console", "xunit.v3.runner.inproc.console", "xunit.v3.runner.inproc.console.aot", "xunit.v3.runner.msbuild",
        "NUnit", "NUnit3TestAdapter", "NUnitLite",
        "MSTest", "MSTest.TestFramework", "MSTest.TestAdapter",
    };

    /// <summary>What a search found: the projects, and the files and folders it skipped.</summary>
    /// <param name="Projects">The projects, sorted by name, each with its files.</param>
    /// <param name="Razor">The Razor files (<c>.razor</c>, <c>.cshtml</c>) that the adapter does not read.</param>
    /// <param name="Links">The links to folders, which the search does not follow.</param>
    /// <param name="Unreadable">The files and folders that the system refused to read; <see cref="Workspace.Build"/> adds the C# files.</param>
    public sealed record Result(List<Project> Projects, List<string> Razor, List<string> Links, List<string> Unreadable)
    {
        /// <summary>The project files that get no C# file, because another project in their folder takes them; sorted.</summary>
        public List<string> Crowded { get; } = [];
    }

    /// <summary>Finds every project under the root, reads its project file, and gives it the C# files in its folder.</summary>
    /// <param name="req">The request: root, include, exclude and tests.</param>
    public static Result Find(Request req)
    {
        var csFiles = new List<string>();
        var projFiles = new List<string>();
        var result = new Result([], [], [], []);
        Walk(req.Root, "", req, csFiles, projFiles, result);
        csFiles.Sort(StringComparer.Ordinal);
        projFiles.Sort(StringComparer.Ordinal);
        result.Razor.Sort(StringComparer.Ordinal);
        result.Links.Sort(StringComparer.Ordinal);

        var projects = result.Projects;
        foreach (var rel in projFiles)
        {
            projects.Add(Read(req.Root, rel));
        }
        foreach (var p in projects)
        {
            p.IsTest = p.Flag("IsTestProject")
                || p.Packages.Any(TestPackages.Contains)
                || (req.Tests.Count > 0 && p.RelDir.Length > 0 && Glob.Matches(p.RelDir, req.Tests));
        }
        // A file belongs to the project in the deepest folder above it. Of several projects in one
        // folder, the first by path that holds no tests takes the files.
        var byDir = new Dictionary<string, Project>(StringComparer.Ordinal);
        foreach (var p in projects.OrderBy(p => p.IsTest))
        {
            if (!byDir.TryAdd(p.RelDir, p))
            {
                result.Crowded.Add(p.RelFile);
            }
        }
        result.Crowded.Sort(StringComparer.Ordinal);
        Project? loose = null;
        foreach (var f in csFiles)
        {
            var dir = ParentDir(f);
            Project? owner = null;
            while (true)
            {
                if (byDir.TryGetValue(dir, out var p))
                {
                    owner = p;
                    break;
                }
                if (dir.Length == 0)
                {
                    break;
                }
                dir = ParentDir(dir);
            }
            if (owner is null)
            {
                loose ??= new Project { Name = RootName(req.Root), RelDir = "" };
                owner = loose;
            }
            if (Compiles(owner, f))
            {
                owner.Files.Add(f);
            }
        }
        if (loose is not null)
        {
            projects.Add(loose);
        }
        projects.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name) is var c && c != 0 ? c : string.CompareOrdinal(a.RelFile, b.RelFile));
        NameApart(projects, req);
        return result;
    }

    /// <summary>Gives each project an ID and an assembly name of its own, since a repository may hold several projects of one name. The first project with code for the map keeps the plain name.</summary>
    /// <param name="projects">The projects, sorted.</param>
    /// <param name="req">The request, for its roots.</param>
    private static void NameApart(List<Project> projects, Request req)
    {
        // Roslyn compares assembly names without regard to case.
        var taken = projects.Select(p => p.Name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var p in projects.OrderBy(p => p.IsTest || p.Files.Count == 0))
        {
            p.Id = p.Assembly = p.Name;
            if (seen.Add(p.Name))
            {
                continue;
            }
            var file = p.RelFile.Length > 0 ? p.RelFile : ".";
            p.Id += "@" + Path.GetRelativePath(req.RepoRoot, Path.Combine(req.Root, file)).Replace('\\', '/');
            for (var n = 2; !taken.Add(p.Assembly); n++)
            {
                p.Assembly = p.Name + "~" + n;
            }
        }
    }

    /// <summary>Returns the folder part of a relative path, or empty at the top.</summary>
    /// <param name="rel">A path with forward slashes.</param>
    public static string ParentDir(string rel)
    {
        var i = rel.LastIndexOf('/');
        return i < 0 ? "" : rel[..i];
    }

    /// <summary>Returns the name of the root folder, for a project without a project file.</summary>
    /// <param name="root">The absolute root.</param>
    private static string RootName(string root) => new DirectoryInfo(root).Name;

    /// <summary>Collects the C#, project and Razor files under a folder, by the request's globs.</summary>
    /// <remarks>It follows no link to a folder: the link's files would count twice, a link to a folder above it would never end, and a link can leave the root.</remarks>
    /// <param name="abs">The folder, absolute.</param>
    /// <param name="rel">The folder, relative to the root.</param>
    /// <param name="req">The request.</param>
    /// <param name="cs">Receives the C# files.</param>
    /// <param name="proj">Receives the project files.</param>
    /// <param name="result">Receives the Razor files, the links to folders and the folders that cannot be read.</param>
    private static void Walk(string abs, string rel, Request req, List<string> cs, List<string> proj, Result result)
    {
        string[] files;
        string[] dirs;
        try
        {
            files = Directory.GetFiles(abs);
            dirs = Directory.GetDirectories(abs);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            if (rel.Length == 0)
            {
                throw new UsageException($"cannot read the root {abs} ({e.Message}); give a folder that you can read");
            }
            result.Unreadable.Add(rel);
            return;
        }
        foreach (var file in files)
        {
            var name = Path.GetFileName(file);
            var r = rel.Length == 0 ? name : rel + "/" + name;
            if (Glob.Matches(r, req.Exclude))
            {
                continue;
            }
            if (name.EndsWith(".csproj", StringComparison.OrdinalIgnoreCase))
            {
                proj.Add(r);
                continue;
            }
            if (req.Include.Count > 0 && !Glob.Matches(r, req.Include))
            {
                continue;
            }
            if (name.EndsWith(".cs", StringComparison.OrdinalIgnoreCase))
            {
                cs.Add(r);
            }
            else if (name.EndsWith(".razor", StringComparison.OrdinalIgnoreCase) || name.EndsWith(".cshtml", StringComparison.OrdinalIgnoreCase))
            {
                result.Razor.Add(r);
            }
        }
        foreach (var dir in dirs)
        {
            var name = Path.GetFileName(dir);
            if (name.StartsWith('.') || SkipDirs.Contains(name))
            {
                continue;
            }
            var r = rel.Length == 0 ? name : rel + "/" + name;
            if (Glob.Matches(r, req.Exclude))
            {
                continue;
            }
            if (new DirectoryInfo(dir).LinkTarget is not null)
            {
                result.Links.Add(r);
                continue;
            }
            Walk(dir, r, req, cs, proj, result);
        }
    }

    /// <summary>Reports whether a project compiles a file: its default globs, less <c>Compile Remove</c>, or only <c>Compile Include</c> without them.</summary>
    /// <param name="p">The project.</param>
    /// <param name="file">The file, relative to the root.</param>
    private static bool Compiles(Project p, string file)
    {
        var local = p.RelDir.Length == 0 ? file : file[(p.RelDir.Length + 1)..];
        if (p.CompileRemoves.Count > 0 && Glob.Matches(local, p.CompileRemoves))
        {
            return false;
        }
        var defaults = p.Prop("EnableDefaultCompileItems") is not { } d || !d.Equals("false", StringComparison.OrdinalIgnoreCase);
        return defaults || Glob.Matches(local, p.CompileIncludes);
    }

    /// <summary>Reads a project file and the nearest <c>Directory.Build.props</c> above it, inside the root.</summary>
    /// <param name="root">The absolute root.</param>
    /// <param name="rel">The project file, relative to the root.</param>
    public static Project Read(string root, string rel)
    {
        var p = new Project
        {
            RelFile = rel,
            RelDir = ParentDir(rel),
            Name = Path.GetFileNameWithoutExtension(rel),
        };
        p.Props["MSBuildProjectName"] = p.Name;
        p.Props["AssemblyName"] = p.Name;
        var props = FindAbove(root, p.RelDir, "Directory.Build.props");
        if (props is not null)
        {
            Load(p, props, root);
        }
        Load(p, Path.Combine(root, rel), root);
        p.Name = p.Prop("AssemblyName") ?? p.Name;
        return p;
    }

    /// <summary>Finds a file in a folder or the nearest folder above it, inside the root.</summary>
    /// <param name="root">The absolute root.</param>
    /// <param name="relDir">The folder to start in, relative to the root.</param>
    /// <param name="name">The file's name.</param>
    private static string? FindAbove(string root, string relDir, string name)
    {
        var dir = relDir;
        while (true)
        {
            var path = Path.Combine(root, dir, name);
            if (File.Exists(path))
            {
                return path;
            }
            if (dir.Length == 0)
            {
                return null;
            }
            dir = ParentDir(dir);
        }
    }

    /// <summary>Reads the properties and items of one MSBuild file into a project. It skips every element with a condition.</summary>
    /// <param name="p">The project to fill.</param>
    /// <param name="path">The file, absolute.</param>
    /// <param name="root">The absolute root, to turn project references into absolute paths.</param>
    private static void Load(Project p, string path, string root)
    {
        XDocument xml;
        try
        {
            xml = XDocument.Load(path);
        }
        catch (Exception e) when (e is System.Xml.XmlException or IOException or UnauthorizedAccessException)
        {
            Console.Error.WriteLine($"{Program.Name}: cannot read {Path.GetRelativePath(root, path).Replace('\\', '/')} as XML ({e.Message}); the project keeps its default settings.");
            return;
        }
        var top = xml.Root;
        if (top is null)
        {
            return;
        }
        if (top.Attribute("Sdk")?.Value is { } sdk)
        {
            AddSdks(p, sdk);
        }
        foreach (var e in top.Elements().Where(e => e.Name.LocalName == "Sdk"))
        {
            AddSdks(p, e.Attribute("Name")?.Value ?? "");
        }
        foreach (var e in top.Elements().Where(e => e.Name.LocalName == "Import" && e.Attribute("Sdk") is not null))
        {
            AddSdks(p, e.Attribute("Sdk")!.Value);
        }
        var dir = Path.GetDirectoryName(path)!;
        foreach (var group in top.Elements().Where(e => e.Attribute("Condition") is null))
        {
            if (group.Name.LocalName == "PropertyGroup")
            {
                foreach (var prop in group.Elements().Where(e => e.Attribute("Condition") is null))
                {
                    p.Props[prop.Name.LocalName] = Expand(p, prop.Value.Trim());
                }
            }
            else if (group.Name.LocalName == "ItemGroup")
            {
                foreach (var item in group.Elements().Where(e => e.Attribute("Condition") is null))
                {
                    LoadItem(p, item, dir);
                }
            }
        }
    }

    /// <summary>Adds the SDK names of an <c>Sdk</c> attribute, without their versions.</summary>
    /// <param name="p">The project.</param>
    /// <param name="value">One or more SDKs, split by semicolons, each perhaps with <c>/version</c>.</param>
    private static void AddSdks(Project p, string value)
    {
        foreach (var part in value.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var name = part.Split('/')[0];
            if (!p.Sdks.Contains(name))
            {
                p.Sdks.Add(name);
            }
        }
    }

    /// <summary>Reads one item of an <c>ItemGroup</c>.</summary>
    /// <param name="p">The project.</param>
    /// <param name="item">The item element.</param>
    /// <param name="dir">The folder of the file that holds the item, absolute.</param>
    private static void LoadItem(Project p, XElement item, string dir)
    {
        var include = item.Attribute("Include")?.Value is { } i ? Expand(p, i.Trim()) : null;
        var remove = item.Attribute("Remove")?.Value is { } r ? Expand(p, r.Trim()) : null;
        switch (item.Name.LocalName)
        {
            case "PackageReference" when include is not null:
                p.Packages.Add(include);
                break;
            case "ProjectReference" when include is not null:
                p.ProjectRefs.Add(Path.GetFullPath(Path.Combine(dir, include.Replace('\\', '/'))));
                break;
            case "FrameworkReference" when include is not null:
                p.Frameworks.Add(include);
                break;
            case "InternalsVisibleTo" when include is not null:
                p.InternalsVisibleTo.Add(include);
                break;
            case "Using" when include is not null:
                if (item.Attribute("Static")?.Value is { } s && s.Equals("true", StringComparison.OrdinalIgnoreCase))
                {
                    p.UsingDirectives.Add($"global using static global::{include};");
                }
                else if (item.Attribute("Alias")?.Value is { } alias)
                {
                    p.UsingDirectives.Add($"global using {alias} = global::{include};");
                }
                else
                {
                    p.Usings.Add(include);
                }
                break;
            case "Using" when remove is not null:
                p.UsingRemoves.Add(remove);
                break;
            case "Compile" when include is not null:
                p.CompileIncludes.AddRange(Globs(include));
                break;
            case "Compile" when remove is not null:
                p.CompileRemoves.AddRange(Globs(remove));
                break;
        }
    }

    /// <summary>Splits an MSBuild item list into globs with forward slashes.</summary>
    /// <param name="value">Items split by semicolons.</param>
    private static IEnumerable<string> Globs(string value) =>
        value.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Select(v => v.Replace('\\', '/'));

    /// <summary>Replaces <c>$(Name)</c> with the value of a property read so far; an unknown property becomes empty.</summary>
    /// <param name="p">The project, with the properties read so far.</param>
    /// <param name="value">The text to expand.</param>
    private static string Expand(Project p, string value)
    {
        if (!value.Contains("$("))
        {
            return value;
        }
        return System.Text.RegularExpressions.Regex.Replace(value, @"\$\(([A-Za-z_][A-Za-z0-9_.-]*)\)", m => p.Props.TryGetValue(m.Groups[1].Value, out var v) ? v : "");
    }
}
