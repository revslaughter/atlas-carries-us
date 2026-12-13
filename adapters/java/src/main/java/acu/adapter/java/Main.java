// Runs the Java adapter: a protocol-1 request on standard input, or flags for
// a run by hand, and one document on standard output.

package acu.adapter.java;

import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The adapter's command line. */
public final class Main {
    /** Holds the entry point only. */
    private Main() {}

    /** The text that {@code -help} prints. */
    static String help() {
        StringBuilder b = new StringBuilder();
        b.append("Usage: acu-adapter-java [--root DIR] [--repo-root DIR] [--include GLOB] [--exclude GLOB]\n")
                .append("                        [--tests GLOB] [--plugin NAME] [--out FILE]\n\n")
                .append("Reads Java code with javac and writes an Atlas Carries Us document. Without --root, it\n")
                .append("reads a protocol-1 request from standard input (docs/adapters.md).\n\n")
                .append("Plugins: ").append(String.join(", ", Plugins.KNOWN)).append(".\n\n")
                .append("Options in a request: sourceRoots, classpath, classpathFile, sourcepath, release.\n\n")
                .append("Limits:\n");
        for (int i = 0; i < Extractor.LIMITS.size(); i++) {
            b.append("  ").append(i + 1).append(". ").append(Extractor.LIMITS.get(i)).append('\n');
        }
        return b.toString();
    }

    /**
     * Reads a request, runs the adapter and writes the document.
     *
     * @param args flags for a run by hand; none to read standard input
     */
    public static void main(String[] args) {
        System.exit(run(args));
    }

    /** Runs the adapter and returns the exit code. */
    static int run(String[] args) {
        PrintStream err = new PrintStream(System.err, true, StandardCharsets.UTF_8);
        String out = null;
        Map<String, Object> request;
        try {
            Map<String, Object> flags = new LinkedHashMap<>();
            List<Object> include = new ArrayList<>();
            List<Object> exclude = new ArrayList<>();
            List<Object> tests = new ArrayList<>();
            List<Object> plugins = new ArrayList<>();
            for (int i = 0; i < args.length; i++) {
                String a = args[i];
                if (a.equals("-help") || a.equals("--help") || a.equals("-h")) {
                    System.out.print(help());
                    return 0;
                }
                if (i + 1 >= args.length) {
                    err.println(Extractor.NAME + ": the flag " + a + " needs a value; see -help.");
                    return 2;
                }
                String v = args[++i];
                switch (a) {
                    case "--root" -> flags.put("root", v);
                    case "--repo-root" -> flags.put("repoRoot", v);
                    case "--include" -> include.add(v);
                    case "--exclude" -> exclude.add(v);
                    case "--tests" -> tests.add(v);
                    case "--plugin" -> plugins.add(Map.of("plugin", v));
                    case "--out" -> out = v;
                    default -> {
                        err.println(Extractor.NAME + ": the flag " + a + " is unknown; see -help.");
                        return 2;
                    }
                }
            }
            if (flags.containsKey("root")) {
                request = new LinkedHashMap<>();
                request.put("protocol", 1L);
                request.put("root", flags.get("root"));
                request.put("repoRoot", flags.getOrDefault("repoRoot", flags.get("root")));
                request.put("include", include);
                request.put("exclude", exclude);
                request.put("tests", tests);
                request.put("entryPoints", plugins);
            } else {
                String text = new String(System.in.readAllBytes(), StandardCharsets.UTF_8);
                Object parsed;
                try {
                    parsed = Json.parse(text);
                } catch (IllegalArgumentException e) {
                    err.println(Extractor.NAME + ": standard input holds no JSON request (" + e.getMessage()
                            + "); pipe a protocol-1 request, or pass --root.");
                    return 2;
                }
                if (!(parsed instanceof Map<?, ?>)) {
                    err.println(Extractor.NAME + ": standard input holds no JSON object; pipe a protocol-1 request.");
                    return 2;
                }
                @SuppressWarnings("unchecked")
                Map<String, Object> m = (Map<String, Object>) parsed;
                request = m;
            }
            Map<String, Object> doc;
            try {
                doc = Extractor.extract(Request.of(request));
            } catch (IllegalArgumentException | Plugins.UnknownPlugin e) {
                err.println(Extractor.NAME + ": " + e.getMessage() + ".");
                return 2;
            }
            @SuppressWarnings("unchecked")
            Map<String, Object> meta = (Map<String, Object>) doc.get("meta");
            meta.put("generated", Instant.now().truncatedTo(ChronoUnit.SECONDS).toString());
            byte[] bytes = Json.write(doc).getBytes(StandardCharsets.UTF_8);
            if (out != null) {
                Files.write(Path.of(out), bytes);
            } else {
                System.out.write(bytes);
                System.out.flush();
            }
            return 0;
        } catch (IOException | RuntimeException e) {
            err.println(Extractor.NAME + ": the run failed (" + e + "); check the request's folders and options.");
            return 1;
        }
    }
}
