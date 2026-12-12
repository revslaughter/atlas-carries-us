// Matches slash-separated paths against the glob patterns of a request, as
// the other adapters do.

using System.Collections.Concurrent;
using System.Text;
using System.Text.RegularExpressions;

namespace Acu.Adapter.CSharp;

/// <summary>Matches paths against glob patterns: <c>**</c> spans folders, <c>*</c> stays inside one name, <c>?</c> takes one character.</summary>
public static class Glob
{
    /// <summary>The compiled patterns, so each pattern compiles once.</summary>
    private static readonly ConcurrentDictionary<string, Regex> Cache = new(StringComparer.Ordinal);

    /// <summary>Turns one glob pattern into a regular expression for a whole path.</summary>
    /// <param name="pattern">The glob, with forward slashes.</param>
    public static Regex Compile(string pattern) => Cache.GetOrAdd(pattern, p =>
    {
        var sb = new StringBuilder("^");
        var i = 0;
        while (i < p.Length)
        {
            if (string.CompareOrdinal(p, i, "**/", 0, 3) == 0)
            {
                sb.Append("(?:.*/)?");
                i += 3;
            }
            else if (string.CompareOrdinal(p, i, "/**", 0, 3) == 0 && i + 3 == p.Length)
            {
                sb.Append("(?:/.*)?");
                i += 3;
            }
            else if (string.CompareOrdinal(p, i, "**", 0, 2) == 0)
            {
                sb.Append(".*");
                i += 2;
            }
            else if (p[i] == '*')
            {
                sb.Append("[^/]*");
                i++;
            }
            else if (p[i] == '?')
            {
                sb.Append("[^/]");
                i++;
            }
            else
            {
                sb.Append(Regex.Escape(p[i].ToString()));
                i++;
            }
        }
        sb.Append('$');
        return new Regex(sb.ToString(), RegexOptions.CultureInvariant);
    });

    /// <summary>Reports whether a path matches any of the patterns.</summary>
    /// <param name="path">A path with forward slashes.</param>
    /// <param name="patterns">The glob patterns.</param>
    public static bool Matches(string path, IEnumerable<string> patterns) =>
        patterns.Any(p => Compile(p).IsMatch(path));
}
