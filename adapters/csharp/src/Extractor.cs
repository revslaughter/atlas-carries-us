// Runs one extraction from a request to a sorted document, and holds the
// limits that the output's notes and the help text list.

namespace Acu.Adapter.CSharp;

/// <summary>Turns a request into a document.</summary>
public static class Extractor
{
    /// <summary>The limits of every run, in plain words; the notes and <c>-help</c> list them.</summary>
    public static readonly string[] Limits =
    [
        "The adapter reads project files as XML and runs no MSBuild, no restore and no build; properties and items with a Condition stay unread, and so do imports of other .props and .targets files.",
        "Package references stay unresolved: types from packages count as unknown, and calls into them make no edges; the option references adds assemblies by hand.",
        "Source generators do not run, so code that they would add does not appear; a partial member without a body stays as declared.",
        "Razor files (.razor, .cshtml) and the code that the Razor compiler makes from them do not appear.",
        "A call through an interface or a base class points at that member; the viewer follows implements and overrides edges to the code that can run.",
        "Calls in field and property initializers, attribute arguments and default values make no edges, and neither do implicit conversions, foreach, await and deconstruction.",
        "A project with several target frameworks reads as its first one, with the reference assemblies of the .NET SDK that runs the adapter; an API that only an older framework holds stays unresolved.",
        "A partial type has one location, from one of its parts; its members keep their own files.",
        "A file that a project links from outside its folder, with Compile Include, does not join that project, so calls from the project into it make no edges; a note names each link.",
    ];

    /// <summary>Runs the adapter on a request and returns the sorted document.</summary>
    /// <param name="req">The request.</param>
    public static Document Run(Request req)
    {
        Plugins.Check(req);
        req.Root = Path.GetFullPath(req.Root);
        req.RepoRoot = Path.GetFullPath(req.RepoRoot.Length > 0 ? req.RepoRoot : req.Root);
        if (!Directory.Exists(req.Root))
        {
            throw new UsageException($"the root {req.Root} is not a folder; give the folder that holds the C# projects");
        }
        var found = ProjectFinder.Find(req);
        var ws = Workspace.Build(req, found);
        return new Extraction(req, ws).Run(found);
    }
}

/// <summary>Runs the steps and assembles the document.</summary>
public sealed partial class Extraction
{
    /// <summary>Runs every step in order and returns the sorted document.</summary>
    /// <param name="found">What the project search found, for the notes.</param>
    public Document Run(ProjectFinder.Result found)
    {
        Collect();
        MakeContainers();
        var symbols = MakeSymbols();
        WalkAll();
        DeclarationEdges();
        RunPlugins();
        foreach (var (unit, names) in externalImports)
        {
            if (containers.TryGetValue(unit, out var c))
            {
                c.ExternalImports = [.. names];
            }
        }
        var doc = new Document
        {
            Containers = [.. containers.Values],
            Symbols = [.. symbols.OrderBy(s => s.Id, StringComparer.Ordinal)],
            Edges = [.. edges.Values
                .OrderBy(e => e.From, StringComparer.Ordinal)
                .ThenBy(e => e.Kind, StringComparer.Ordinal)
                .ThenBy(e => e.Line ?? 0)
                .ThenBy(e => e.To, StringComparer.Ordinal)],
        };
        var eps = FinishEntryPoints();
        doc.EntryPoints = eps.Count > 0 ? eps : null;
        if (tests.Count > 0)
        {
            doc.Tests = new SortedDictionary<string, List<TestUse>>(StringComparer.Ordinal);
            foreach (var (id, uses) in tests)
            {
                doc.Tests[id] = [.. uses.Values
                    .OrderBy(t => t.Location.Path, StringComparer.Ordinal)
                    .ThenBy(t => t.Location.Line)
                    .ThenBy(t => t.Name, StringComparer.Ordinal)];
            }
        }
        var root = Path.GetRelativePath(req.RepoRoot, req.Root).Replace('\\', '/');
        doc.Meta = new Meta
        {
            Tool = new Tool { Name = Program.Name, Version = Program.Version },
            Languages = ["cs"],
            Adapters = [new AdapterRun { Name = "csharp", Version = Program.Version, Language = "cs", Root = root.Length == 0 ? "." : root, Notes = Notes(found) }],
        };
        return doc;
    }

    /// <summary>Returns the notes of the run: the limits, then what this run could not resolve.</summary>
    /// <param name="found">What the project search found.</param>
    private List<string> Notes(ProjectFinder.Result found)
    {
        var notes = new List<string>(Extractor.Limits);
        var total = callsMapped + callsOutside + callsCandidate + callsUnresolved;
        notes.Add($"Of {total} call sites, {callsMapped} resolved to code on the map, {callsOutside} to outside code, {callsCandidate} to one candidate of a failed overload resolution (heuristic), and {callsUnresolved} to nothing.");
        var packages = ws.Projects.SelectMany(p => p.Packages).Distinct(StringComparer.OrdinalIgnoreCase).Order(StringComparer.Ordinal).ToList();
        if (packages.Count > 0)
        {
            notes.Add($"The projects reference {packages.Count} packages, which the adapter does not restore: {string.Join(", ", packages)}.");
        }
        if (ws.MissingProjects.Count > 0)
        {
            notes.Add("These project references name no project under the root: " + string.Join(", ", ws.MissingProjects) + ".");
        }
        var linked = ws.Projects.SelectMany(p => p.LinkedIncludes(req.Root).Select(g => $"{p.Id} links {g}")).Order(StringComparer.Ordinal).ToList();
        if (linked.Count > 0)
        {
            notes.Add("These linked files do not join the project that links them: " + string.Join(", ", linked) + ".");
        }
        if (unreadMethodLists > 0)
        {
            notes.Add((unreadMethodLists == 1 ? "1 MapMethods call lists" : $"{unreadMethodLists} MapMethods calls list") + " HTTP methods that the adapter cannot read, so the map lacks those routes.");
        }
        if (lostPrefixes > 0)
        {
            notes.Add((lostPrefixes == 1 ? "1 route call uses" : $"{lostPrefixes} route calls use") + " a route builder from a field or property that the adapter cannot follow, so a MapGroup prefix may be missing.");
        }
        if (unprovenRoutes > 0)
        {
            notes.Add((unprovenRoutes == 1 ? "1 Map* call binds" : $"{unprovenRoutes} Map* calls bind") + " to no method, on a receiver that the adapter cannot tell is a route builder, so the map shows no route there.");
        }
        if (found.Crowded.Count > 0)
        {
            notes.Add("These projects get no C# file, because another project in their folder takes the files: " + string.Join(", ", found.Crowded) + ".");
        }
        if (found.Razor.Count > 0)
        {
            notes.Add(found.Razor.Count == 1 ? "1 Razor file stays out of the map." : $"{found.Razor.Count} Razor files stay out of the map.");
        }
        if (found.Links.Count > 0)
        {
            notes.Add("The adapter follows no link to a folder, so it left out what sits behind these: " + string.Join(", ", found.Links) + ".");
        }
        if (found.Unreadable.Count > 0)
        {
            var what = found.Unreadable.Count == 1 ? "1 file or folder" : $"{found.Unreadable.Count} files or folders";
            notes.Add($"The adapter could not read {what} and left them out of the map: {string.Join(", ", found.Unreadable.Order(StringComparer.Ordinal))}.");
        }
        if (!ws.ReferencePacks)
        {
            notes.Add("The .NET SDK's reference assemblies were not found, so the runtime's own assemblies stand in for them.");
        }
        if (ws.MissingWeb)
        {
            notes.Add("A web project found no ASP.NET Core assemblies; install the .NET SDK, whose packs folder holds them.");
        }
        var tests = ws.Projects.Where(p => p.IsTest).Select(p => p.Id).ToList();
        if (tests.Count > 0)
        {
            notes.Add("These projects hold tests, which the map shows as the tests of the code they use: " + string.Join(", ", tests) + ".");
        }
        return notes;
    }
}
