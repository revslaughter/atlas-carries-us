// The C# adapter's test runner: a console program with no test framework.
// It runs each test case, writes one line for each failure to standard
// error, and exits with 1 when any case fails.

namespace Acu.Adapter.CSharp.Tests;

/// <summary>Runs every test case and reports the failures.</summary>
public static class Runner
{
    /// <summary>The program's name, which starts every message.</summary>
    public const string Name = "acu-adapter-csharp-tests";

    /// <summary>Runs the cases of every test class; returns 0 when all pass.</summary>
    /// <param name="args">Unused.</param>
    public static int Main(string[] args)
    {
        var cases = new List<(string Name, Action Run)>();
        cases.AddRange(FixtureTests.Cases());
        cases.AddRange(FactTests.Cases());
        cases.AddRange(PartTests.Cases());
        var failed = 0;
        foreach (var (name, run) in cases)
        {
            try
            {
                run();
            }
            catch (Exception e)
            {
                failed++;
                var why = e is CheckException ? e.Message : e.ToString();
                Console.Error.WriteLine($"{Name}: FAIL {name}: {why}");
            }
        }
        Console.Error.WriteLine($"{Name}: {cases.Count - failed} of {cases.Count} tests pass.");
        return failed == 0 ? 0 : 1;
    }
}

/// <summary>Reports a check that failed; its message reads as a sentence.</summary>
/// <param name="message">What the check expected and what it found.</param>
public sealed class CheckException(string message) : Exception(message);

/// <summary>Holds the checks that the test cases call.</summary>
public static class Check
{
    /// <summary>Fails with a message when a condition does not hold.</summary>
    /// <param name="condition">The condition.</param>
    /// <param name="message">What should hold.</param>
    public static void True(bool condition, string message)
    {
        if (!condition)
        {
            throw new CheckException(message);
        }
    }

    /// <summary>Fails when two values differ, and names both.</summary>
    /// <typeparam name="T">The type of the values.</typeparam>
    /// <param name="want">The value that the test expects.</param>
    /// <param name="got">The value that the code gave.</param>
    /// <param name="what">What the values describe.</param>
    public static void Equal<T>(T want, T got, string what)
    {
        if (!EqualityComparer<T>.Default.Equals(want, got))
        {
            throw new CheckException($"{what}: want {want}, got {got}");
        }
    }

    /// <summary>Fails unless an action throws a <see cref="UsageException"/> whose message holds a text.</summary>
    /// <param name="action">The action.</param>
    /// <param name="text">A part of the expected message.</param>
    public static void Refuses(Action action, string text)
    {
        try
        {
            action();
        }
        catch (UsageException e)
        {
            True(e.Message.Contains(text, StringComparison.Ordinal), $"the message \"{e.Message}\" names {text}");
            return;
        }
        throw new CheckException($"the action ran without a UsageException that names {text}");
    }
}

/// <summary>Finds the files that the tests read: the fixture, the golden file and the schema.</summary>
public static class Paths
{
    /// <summary>The repository's root: the nearest folder above the tests' build that holds <c>schema/atlas.schema.json</c>.</summary>
    public static readonly string Repo = FindRepo();

    /// <summary>The adapter's folder, <c>adapters/csharp</c>.</summary>
    public static string Adapter => Path.Combine(Repo, "adapters", "csharp");

    /// <summary>The invented fixture project.</summary>
    public static string Fixture => Path.Combine(Adapter, "testdata", "fixture");

    /// <summary>The golden file: the fixture's map, byte for byte.</summary>
    public static string Golden => Path.Combine(Adapter, "testdata", "golden", "fixture.json");

    /// <summary>The data format's JSON Schema.</summary>
    public static string Schema => Path.Combine(Repo, "schema", "atlas.schema.json");

    /// <summary>Walks up from the build folder and the working folder to the repository's root.</summary>
    private static string FindRepo()
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Directory.GetCurrentDirectory() })
        {
            for (var dir = new DirectoryInfo(start); dir is not null; dir = dir.Parent)
            {
                if (File.Exists(Path.Combine(dir.FullName, "schema", "atlas.schema.json"))
                    && Directory.Exists(Path.Combine(dir.FullName, "adapters", "csharp")))
                {
                    return dir.FullName;
                }
            }
        }
        throw new CheckException("no folder above the tests holds schema/atlas.schema.json; run the tests inside the repository");
    }
}
