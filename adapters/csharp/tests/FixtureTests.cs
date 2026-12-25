// Maps the invented fixture and checks the whole output: the golden file,
// two runs that agree byte for byte, the schema, and IDs that differ and
// resolve. Rewrite the golden file after a deliberate change with
// UPDATE_GOLDEN=1 adapters/csharp/check.sh, then read the diff.

using System.Text.Json.Nodes;

namespace Acu.Adapter.CSharp.Tests;

/// <summary>Checks the fixture's map as a whole.</summary>
public static class FixtureTests
{
    /// <summary>The fixture's map, made once for every test.</summary>
    public static readonly Lazy<Document> Map = new(Run);

    /// <summary>The fixture's map as JSON text.</summary>
    public static readonly Lazy<string> Text = new(() => Output.Write(Map.Value));

    /// <summary>Maps the fixture with every plugin, as acu would ask.</summary>
    public static Document Run() => Extractor.Run(new Request
    {
        Protocol = 1,
        RepoRoot = Paths.Fixture,
        Root = Paths.Fixture,
        EntryPoints = Plugins.Known.Select(p => new PluginRequest { Plugin = p }).ToList(),
    });

    /// <summary>Lists the test cases of this class.</summary>
    public static IEnumerable<(string, Action)> Cases() =>
    [
        ("the output matches the golden file", Golden),
        ("two runs give the same bytes", () => Check.True(Text.Value == Output.Write(Run()), "a second run gives the same bytes")),
        ("the output follows the schema", Schema),
        ("no two containers, symbols or entry points share an ID", IdsDiffer),
        ("every edge, test and handler names a container or symbol of the map", EdgesResolve),
        ("every list comes sorted", Sorted),
    ];

    /// <summary>Compares the output with <c>testdata/golden/fixture.json</c>; <c>UPDATE_GOLDEN=1</c> rewrites the file first.</summary>
    private static void Golden()
    {
        if (Environment.GetEnvironmentVariable("UPDATE_GOLDEN") is { Length: > 0 })
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Paths.Golden)!);
            File.WriteAllText(Paths.Golden, Text.Value);
        }
        Check.True(File.Exists(Paths.Golden), "testdata/golden/fixture.json exists; run with UPDATE_GOLDEN=1 to write it");
        var want = File.ReadAllText(Paths.Golden);
        if (want == Text.Value)
        {
            return;
        }
        var a = want.Split('\n');
        var b = Text.Value.Split('\n');
        var line = Enumerable.Range(0, Math.Min(a.Length, b.Length)).FirstOrDefault(i => a[i] != b[i], Math.Min(a.Length, b.Length));
        var wantLine = line < a.Length ? a[line].Trim() : "(end of file)";
        var gotLine = line < b.Length ? b[line].Trim() : "(end of file)";
        throw new CheckException($"the output differs from the golden file at line {line + 1}: want {wantLine}, got {gotLine}; run with UPDATE_GOLDEN=1 after a deliberate change, then read the diff");
    }

    /// <summary>Validates the output against <c>schema/atlas.schema.json</c>.</summary>
    private static void Schema()
    {
        var schema = JsonNode.Parse(File.ReadAllText(Paths.Schema))!.AsObject();
        var doc = JsonNode.Parse(Text.Value)!.AsObject();
        doc["meta"]!["generated"] = "2000-01-01T00:00:00Z";
        var errors = new SchemaCheck(schema).Validate(doc, schema);
        Check.True(errors.Count == 0, "the output follows the schema; it breaks these rules: " + string.Join("; ", errors.Take(10)));
    }

    /// <summary>Checks that no two containers, symbols or entry points share an ID.</summary>
    private static void IdsDiffer()
    {
        var d = Map.Value;
        var ids = d.Containers.Select(c => c.Id).Concat(d.Symbols.Select(s => s.Id)).Concat((d.EntryPoints ?? []).Select(e => e.Id)).ToList();
        var twice = ids.GroupBy(i => i).Where(g => g.Count() > 1).Select(g => g.Key).ToList();
        Check.True(twice.Count == 0, "no ID appears twice; these do: " + string.Join(", ", twice));
    }

    /// <summary>Checks that every edge, test key, handler, parent and type reference names a container or symbol of the map.</summary>
    private static void EdgesResolve()
    {
        var d = Map.Value;
        var known = d.Containers.Select(c => c.Id).Concat(d.Symbols.Select(s => s.Id)).ToHashSet(StringComparer.Ordinal);
        foreach (var e in d.Edges)
        {
            Check.True(known.Contains(e.From) && known.Contains(e.To), $"the {e.Kind} edge {e.From} -> {e.To} names known IDs");
        }
        foreach (var ep in d.EntryPoints ?? [])
        {
            Check.True(known.Contains(ep.Handler), $"the handler {ep.Handler} of {ep.Id} sits on the map");
        }
        foreach (var key in d.Tests?.Keys.ToList() ?? [])
        {
            Check.True(known.Contains(key), $"the tested symbol {key} sits on the map");
        }
        foreach (var s in d.Symbols)
        {
            Check.True(known.Contains(s.Parent), $"the parent {s.Parent} of {s.Id} sits on the map");
            var refs = (s.Signature?.Params ?? []).Concat(s.Signature?.Results ?? []).SelectMany(p => p.Refs ?? []).Concat(s.Type?.Refs ?? []);
            foreach (var r in refs)
            {
                Check.True(known.Contains(r), $"the type reference {r} of {s.Id} sits on the map");
            }
        }
        foreach (var c in d.Containers.Where(c => c.Parent is not null))
        {
            Check.True(known.Contains(c.Parent!), $"the parent {c.Parent} of {c.Id} sits on the map");
        }
    }

    /// <summary>Checks the order of every list that the adapter writes (AGENTS.md rule 6).</summary>
    private static void Sorted()
    {
        var d = Map.Value;
        static void Ordered(IEnumerable<string> list, string what)
        {
            var l = list.ToList();
            Check.True(l.SequenceEqual(l.Order(StringComparer.Ordinal)), $"the {what} come sorted");
        }
        Ordered(d.Containers.Select(c => c.Id), "containers");
        Ordered(d.Symbols.Select(s => s.Id), "symbols");
        Ordered((d.EntryPoints ?? []).Select(e => e.Id), "entry points");
        Ordered(d.Edges.Select(e => e.From), "edges, by user,");
        foreach (var s in d.Symbols)
        {
            Ordered(s.Modifiers ?? [], $"modifiers of {s.Id}");
        }
        foreach (var c in d.Containers)
        {
            Ordered(c.ExternalImports ?? [], $"outside imports of {c.Id}");
        }
    }
}
