// Holds one protocol-1 request: the folders to read, the globs, the
// adapter's options and the entry-point plugins to run.

package acu.adapter.java;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * One protocol-1 request, as {@code acu} writes it to the adapter's standard
 * input (docs/adapters.md).
 *
 * @param repoRoot the repository's root; output paths start there
 * @param root the folder to read
 * @param include globs of files to read, relative to the root; empty means all
 * @param exclude globs of files and folders to leave out
 * @param tests globs of test files; empty means the adapter's defaults
 * @param options the adapter's own options
 * @param plugins the names of the entry-point plugins to run
 */
record Request(
        Path repoRoot,
        Path root,
        List<String> include,
        List<String> exclude,
        List<String> tests,
        Map<String, Object> options,
        List<String> plugins) {

    /**
     * Builds a request from its JSON form.
     *
     * @param json the parsed request
     * @return the request
     * @throws IllegalArgumentException when a field has the wrong shape
     */
    static Request of(Map<String, Object> json) {
        Object protocol = json.get("protocol");
        if (!(protocol instanceof Long n) || n != 1L) {
            throw new IllegalArgumentException(
                    "the request speaks protocol " + protocol + "; this adapter speaks protocol 1 only");
        }
        String root = text(json, "root");
        String repoRoot = json.containsKey("repoRoot") ? text(json, "repoRoot") : root;
        List<String> plugins = new ArrayList<>();
        Object eps = json.get("entryPoints");
        if (eps instanceof List<?> l) {
            for (Object o : l) {
                if (o instanceof Map<?, ?> m && m.get("plugin") instanceof String p) {
                    plugins.add(p);
                } else {
                    throw new IllegalArgumentException("each entry in entryPoints needs a plugin name");
                }
            }
        }
        return new Request(
                Path.of(repoRoot).toAbsolutePath().normalize(),
                Path.of(root).toAbsolutePath().normalize(),
                strings(json.get("include"), "include"),
                strings(json.get("exclude"), "exclude"),
                strings(json.get("tests"), "tests"),
                object(json.get("options")),
                plugins);
    }

    /** Reads a required text field. */
    private static String text(Map<String, Object> json, String key) {
        if (json.get(key) instanceof String s && !s.isEmpty()) {
            return s;
        }
        throw new IllegalArgumentException("the request gives no " + key);
    }

    /**
     * Reads a list of strings, or an empty list when the value is absent.
     *
     * @param v the value
     * @param what the field's name, for the message
     * @return the strings
     */
    static List<String> strings(Object v, String what) {
        List<String> out = new ArrayList<>();
        if (v == null) {
            return out;
        }
        if (!(v instanceof List<?> l)) {
            throw new IllegalArgumentException(what + " must hold a list of strings");
        }
        for (Object o : l) {
            if (!(o instanceof String s)) {
                throw new IllegalArgumentException(what + " must hold a list of strings");
            }
            out.add(s);
        }
        return out;
    }

    /** Reads the options object, or an empty one. */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> object(Object v) {
        if (v == null) {
            return Map.of();
        }
        if (v instanceof Map<?, ?> m) {
            return (Map<String, Object>) m;
        }
        throw new IllegalArgumentException("options must hold an object");
    }

    /**
     * Reads an option that holds a list of strings.
     *
     * @param key the option's name
     * @return the strings, or an empty list
     */
    List<String> optionList(String key) {
        return strings(options.get(key), "options." + key);
    }

    /**
     * Reads an option that holds one string or number.
     *
     * @param key the option's name
     * @return the text, or {@code null} when the option is absent
     */
    String optionText(String key) {
        Object v = options.get(key);
        if (v == null) {
            return null;
        }
        if (v instanceof String s) {
            return s;
        }
        if (v instanceof Long || v instanceof Double) {
            return v instanceof Double d && d % 1 == 0 ? Long.toString(d.longValue()) : v.toString();
        }
        throw new IllegalArgumentException("options." + key + " must hold a string");
    }

    /**
     * Turns a root-relative or absolute path into a repository-relative one
     * with forward slashes.
     *
     * @param p a path
     * @return the path relative to {@link #repoRoot}, or {@code "."} for the
     *     root itself
     */
    String repoPath(Path p) {
        String s = repoRoot.relativize(p.toAbsolutePath().normalize()).toString().replace('\\', '/');
        return s.isEmpty() ? "." : s;
    }
}
