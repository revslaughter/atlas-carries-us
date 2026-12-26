// The C# adapter's entry point: reads a protocol 1 request from standard
// input, or flags by hand, and writes one document to standard output.

using System.Text.Json;

namespace Acu.Adapter.CSharp;

/// <summary>Runs the C# adapter from the command line.</summary>
public static class Program
{
    /// <summary>The program's name, which starts every message.</summary>
    public const string Name = "acu-adapter-csharp";

    /// <summary>The adapter's version, written to <c>meta.adapters</c>.</summary>
    public const string Version = "0.1.0";

    /// <summary>Reads a request, runs the adapter and writes the document; returns the exit code.</summary>
    /// <param name="args">The flags of a run by hand; without <c>--root</c>, the request comes from standard input.</param>
    public static int Main(string[] args)
    {
        try
        {
            return Run(args);
        }
        catch (Exception e)
        {
            Console.Error.WriteLine($"{Name}: the run failed ({e.GetType().Name}: {OneLine(e.Message)}); report this message in an issue of Atlas Carries Us.");
            return 1;
        }
    }

    /// <summary>Returns a text on one line, so a message stays one line.</summary>
    /// <param name="text">The text.</param>
    private static string OneLine(string text) => string.Join(" ", text.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries));

    /// <summary>Runs one request and returns the exit code; <see cref="Main"/> reports the errors that it does not expect.</summary>
    /// <param name="args">The command line.</param>
    private static int Run(string[] args)
    {
        Request request;
        string? outPath = null;
        try
        {
            var flags = Flags.Parse(args);
            if (flags.Help)
            {
                Console.Out.Write(Help());
                return 0;
            }
            outPath = flags.Out;
            request = flags.Root is null ? Request.Read(Console.In.ReadToEnd()) : flags.ToRequest();
        }
        catch (UsageException e)
        {
            Console.Error.WriteLine($"{Name}: {e.Message}");
            return 2;
        }
        if (request.Protocol != 1)
        {
            Console.Error.WriteLine($"{Name}: the request speaks protocol {request.Protocol}; this adapter speaks protocol 1 only.");
            return 2;
        }
        Document doc;
        try
        {
            doc = Extractor.Run(request);
        }
        catch (UsageException e)
        {
            Console.Error.WriteLine($"{Name}: {e.Message}");
            return 2;
        }
        doc.Meta.Generated = DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", System.Globalization.CultureInfo.InvariantCulture);
        var text = Output.Write(doc);
        if (outPath is null)
        {
            using var stdout = Console.OpenStandardOutput();
            stdout.Write(System.Text.Encoding.UTF8.GetBytes(text));
        }
        else
        {
            try
            {
                File.WriteAllText(outPath, text);
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                Console.Error.WriteLine($"{Name}: cannot write {outPath} ({OneLine(e.Message)}); create its folder, or give --out a file that you can write.");
                return 1;
            }
        }
        return 0;
    }

    /// <summary>Builds the text that <c>-help</c> prints: the flags, the plugins and the limits.</summary>
    public static string Help()
    {
        var w = new StringWriter { NewLine = "\n" };
        w.WriteLine($"usage: {Name} [--root DIR] [--repo-root DIR] [--include GLOB] [--exclude GLOB] [--tests GLOB] [--plugin NAME] [--out FILE]");
        w.WriteLine();
        w.WriteLine("Reads C# code with Roslyn and writes an Atlas Carries Us document.");
        w.WriteLine("Without --root, it reads a protocol-1 request from standard input.");
        w.WriteLine();
        w.WriteLine("  --root DIR        the folder to read");
        w.WriteLine("  --repo-root DIR   the repository root; paths in the output start there (default: --root)");
        w.WriteLine("  --include GLOB    a glob of files to read (repeatable)");
        w.WriteLine("  --exclude GLOB    a glob of files to leave out (repeatable)");
        w.WriteLine("  --tests GLOB      a glob of test files (repeatable)");
        w.WriteLine("  --plugin NAME     an entry-point plugin to run (repeatable)");
        w.WriteLine("  --out FILE        write the document to this file instead of standard output");
        w.WriteLine();
        w.WriteLine("Plugins: " + string.Join(", ", Plugins.Known) + ".");
        w.WriteLine();
        w.WriteLine("Limits:");
        for (var i = 0; i < Extractor.Limits.Length; i++)
        {
            w.WriteLine($"  {i + 1}. {Extractor.Limits[i]}");
        }
        return w.ToString();
    }
}

/// <summary>Reports a request or flag that the adapter cannot serve; the message names the next step.</summary>
/// <param name="message">What went wrong, and what to do.</param>
public sealed class UsageException(string message) : Exception(message);

/// <summary>Holds the flags of a run by hand.</summary>
internal sealed class Flags
{
    /// <summary>Whether the reader asked for the help text.</summary>
    public bool Help { get; private set; }

    /// <summary>The folder to read, from <c>--root</c>.</summary>
    public string? Root { get; private set; }

    /// <summary>The repository root, from <c>--repo-root</c>.</summary>
    public string? RepoRoot { get; private set; }

    /// <summary>The file to write, from <c>--out</c>.</summary>
    public string? Out { get; private set; }

    /// <summary>The globs of files to read.</summary>
    public List<string> Include { get; } = [];

    /// <summary>The globs of files to leave out.</summary>
    public List<string> Exclude { get; } = [];

    /// <summary>The globs of test files.</summary>
    public List<string> Tests { get; } = [];

    /// <summary>The plugins to run.</summary>
    public List<string> Plugins { get; } = [];

    /// <summary>Reads the flags; throws a <see cref="UsageException"/> on an unknown one.</summary>
    /// <param name="args">The command line, without the program's name.</param>
    public static Flags Parse(string[] args)
    {
        var f = new Flags();
        for (var i = 0; i < args.Length; i++)
        {
            var a = args[i];
            string Value() => i + 1 < args.Length ? args[++i] : throw new UsageException($"the flag {a} needs a value; see -help");
            switch (a)
            {
                case "-h" or "-help" or "--help":
                    f.Help = true;
                    break;
                case "--root":
                    f.Root = Value();
                    break;
                case "--repo-root":
                    f.RepoRoot = Value();
                    break;
                case "--out":
                    f.Out = Value();
                    break;
                case "--include":
                    f.Include.Add(Value());
                    break;
                case "--exclude":
                    f.Exclude.Add(Value());
                    break;
                case "--tests":
                    f.Tests.Add(Value());
                    break;
                case "--plugin":
                    f.Plugins.Add(Value());
                    break;
                default:
                    throw new UsageException($"the flag {a} is unknown; see -help");
            }
        }
        return f;
    }

    /// <summary>Turns the flags into a request, with absolute folders.</summary>
    public Request ToRequest()
    {
        var root = Path.GetFullPath(Root!);
        return new Request
        {
            Protocol = 1,
            Root = root,
            RepoRoot = RepoRoot is null ? root : Path.GetFullPath(RepoRoot),
            Include = Include,
            Exclude = Exclude,
            Tests = Tests,
            EntryPoints = Plugins.Select(p => new PluginRequest { Plugin = p }).ToList(),
        };
    }
}

/// <summary>Holds one protocol 1 request: what to read and which plugins to run.</summary>
public sealed class Request
{
    /// <summary>The protocol version; this adapter speaks 1.</summary>
    public int Protocol { get; set; }

    /// <summary>The repository's root, an absolute path; output paths start there.</summary>
    public string RepoRoot { get; set; } = "";

    /// <summary>The folder to read, an absolute path inside <see cref="RepoRoot"/>.</summary>
    public string Root { get; set; } = "";

    /// <summary>Globs of files to read, relative to <see cref="Root"/>; empty reads every file.</summary>
    public List<string> Include { get; set; } = [];

    /// <summary>Globs of files to leave out, relative to <see cref="Root"/>.</summary>
    public List<string> Exclude { get; set; } = [];

    /// <summary>Globs of test files, relative to <see cref="Root"/>.</summary>
    public List<string> Tests { get; set; } = [];

    /// <summary>The options that only this adapter reads (<c>references</c>, <c>defineConstants</c>).</summary>
    public JsonElement Options { get; set; }

    /// <summary>The entry-point plugins to run.</summary>
    public List<PluginRequest> EntryPoints { get; set; } = [];

    /// <summary>Reads a request from JSON text; throws a <see cref="UsageException"/> when the text holds none.</summary>
    /// <param name="json">The text of standard input.</param>
    public static Request Read(string json)
    {
        try
        {
            var opts = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
            return JsonSerializer.Deserialize<Request>(json, opts)
                ?? throw new UsageException("standard input holds no JSON request; pipe a protocol-1 request, or pass --root");
        }
        catch (JsonException e)
        {
            throw new UsageException($"standard input holds no JSON request ({e.Message}); pipe a protocol-1 request, or pass --root");
        }
    }

    /// <summary>Returns a list of strings from <see cref="Options"/>, or an empty list.</summary>
    /// <param name="key">The option's name.</param>
    public List<string> OptionList(string key)
    {
        if (Options.ValueKind != JsonValueKind.Object || !Options.TryGetProperty(key, out var v))
        {
            return [];
        }
        if (v.ValueKind != JsonValueKind.Array || v.EnumerateArray().Any(x => x.ValueKind != JsonValueKind.String))
        {
            throw new UsageException($"the option {key} must list strings; fix it in atlas.yaml");
        }
        return v.EnumerateArray().Select(x => x.GetString()!).ToList();
    }
}

/// <summary>Names one entry-point plugin to run, with its options.</summary>
public sealed class PluginRequest
{
    /// <summary>The plugin's name, such as <c>aspnetcore</c>.</summary>
    public string Plugin { get; set; } = "";

    /// <summary>The plugin's options; this adapter's plugins take none.</summary>
    public JsonElement Options { get; set; }
}
