// Matches slash-separated paths against the glob patterns of a request, with
// the same rules as the other adapters.

package acu.adapter.java;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

/**
 * Matches paths against glob patterns: {@code **} matches any number of
 * folders, {@code *} any run of characters inside one name, and {@code ?} one
 * character.
 */
final class Glob {
    /** Patterns already turned into regular expressions. */
    private static final Map<String, Pattern> CACHE = new ConcurrentHashMap<>();

    /** Holds static methods only. */
    private Glob() {}

    /**
     * Turns one glob pattern into a regular expression for a whole path.
     *
     * @param glob the pattern, such as {@code **}{@code /src/test/**}
     * @return the regular expression
     */
    static Pattern compile(String glob) {
        return CACHE.computeIfAbsent(glob, Glob::translate);
    }

    /** Builds the regular expression of a pattern. */
    private static Pattern translate(String g) {
        StringBuilder out = new StringBuilder("^");
        int i = 0;
        while (i < g.length()) {
            if (g.startsWith("**/", i)) {
                out.append("(?:.*/)?");
                i += 3;
            } else if (g.startsWith("/**", i) && i + 3 == g.length()) {
                out.append("(?:/.*)?");
                i += 3;
            } else if (g.startsWith("**", i)) {
                out.append(".*");
                i += 2;
            } else if (g.charAt(i) == '*') {
                out.append("[^/]*");
                i++;
            } else if (g.charAt(i) == '?') {
                out.append("[^/]");
                i++;
            } else {
                out.append(Pattern.quote(String.valueOf(g.charAt(i))));
                i++;
            }
        }
        return Pattern.compile(out.append('$').toString());
    }

    /**
     * Reports whether a path matches any of the patterns.
     *
     * @param path a path with forward slashes
     * @param globs the patterns
     * @return {@code true} when one pattern matches the whole path
     */
    static boolean any(String path, List<String> globs) {
        for (String g : globs) {
            if (compile(g).matcher(path).matches()) {
                return true;
            }
        }
        return false;
    }
}
