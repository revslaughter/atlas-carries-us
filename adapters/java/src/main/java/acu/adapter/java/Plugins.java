// The Java adapter's entry-point plugins: Spring MVC routes, JAX-RS
// resources, and the main methods that the JDK launcher runs.

package acu.adapter.java;

import com.sun.source.tree.ClassTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.util.TreePath;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.type.ArrayType;
import javax.lang.model.type.TypeKind;
import javax.lang.model.type.TypeMirror;

/** Runs the entry-point plugins that a request names. */
final class Plugins {
    /** The plugins this adapter knows, sorted. */
    static final List<String> KNOWN = List.of("java-main", "jaxrs", "spring-mvc");

    /** A request named a plugin that this adapter does not know. */
    static final class UnknownPlugin extends RuntimeException {
        /** Keeps the serial form stable. */
        private static final long serialVersionUID = 1L;

        /** Builds the message that names the plugin and the known ones. */
        UnknownPlugin(String name) {
            super("the request names the plugin " + name + ", which this adapter does not know; use "
                    + String.join(", ", KNOWN));
        }
    }

    /** Spring's annotations that make a class a controller. */
    private static final Set<String> SPRING_CONTROLLER = Set.of(
            "org.springframework.stereotype.Controller", "org.springframework.web.bind.annotation.RestController");

    /** Spring's general mapping annotation. */
    private static final Set<String> SPRING_REQUEST_MAPPING =
            Set.of("org.springframework.web.bind.annotation.RequestMapping");

    /** Spring's mapping annotations with a fixed HTTP method. */
    private static final Map<String, String> SPRING_VERBS = Map.of(
            "org.springframework.web.bind.annotation.GetMapping", "GET",
            "org.springframework.web.bind.annotation.PostMapping", "POST",
            "org.springframework.web.bind.annotation.PutMapping", "PUT",
            "org.springframework.web.bind.annotation.DeleteMapping", "DELETE",
            "org.springframework.web.bind.annotation.PatchMapping", "PATCH");

    /** JAX-RS's {@code @Path}, in both packages. */
    private static final Set<String> JAXRS_PATH = Set.of("jakarta.ws.rs.Path", "javax.ws.rs.Path");

    /** JAX-RS's method annotations, in both packages. */
    private static final Map<String, String> JAXRS_VERBS = jaxrsVerbs();

    /** The extractor whose symbols the plugins read. */
    private final Extractor x;

    /** Starts the plugins over one extractor. */
    Plugins(Extractor x) {
        this.x = x;
    }

    /**
     * Fails on a plugin that this adapter does not know.
     *
     * @param plugins the names in the request
     * @throws UnknownPlugin for the first unknown name
     */
    static void check(List<String> plugins) {
        for (String p : plugins) {
            if (!KNOWN.contains(p)) {
                throw new UnknownPlugin(p);
            }
        }
    }

    /** Maps each JAX-RS method annotation of both packages to its HTTP method. */
    private static Map<String, String> jaxrsVerbs() {
        Map<String, String> m = new HashMap<>();
        for (String verb : List.of("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS")) {
            m.put("jakarta.ws.rs." + verb, verb);
            m.put("javax.ws.rs." + verb, verb);
        }
        return m;
    }

    /**
     * Runs the named plugins and returns their entry points, sorted by ID,
     * with an {@code @<file>:<line>} suffix on each later duplicate.
     *
     * @param plugins the plugins to run
     * @return the entry points
     */
    List<Map<String, Object>> run(List<String> plugins) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Sym s : x.syms) {
            if (!(s.path.getLeaf() instanceof ClassTree)) {
                continue;
            }
            if (plugins.contains("spring-mvc")) {
                spring(s, out);
            }
            if (plugins.contains("jaxrs")) {
                jaxrs(s, out);
            }
            if (plugins.contains("java-main")) {
                main(s, out);
            }
        }
        out.sort(Comparator.comparing((Map<String, Object> e) -> (String) e.get("id"))
                .thenComparing(e -> (String) loc(e).get("path"))
                .thenComparingInt(e -> (Integer) loc(e).get("line")));
        Map<String, Integer> seen = new HashMap<>();
        for (Map<String, Object> e : out) {
            String id = (String) e.get("id");
            if (seen.merge(id, 1, Integer::sum) > 1) {
                e.put("id", id + "@" + loc(e).get("path") + ":" + loc(e).get("line"));
            }
        }
        out.sort(Comparator.comparing(e -> (String) e.get("id")));
        return out;
    }

    /** Returns an entry point's registration place. */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> loc(Map<String, Object> e) {
        return (Map<String, Object>) e.get("registeredAt");
    }

    /** Finds the routes of one Spring MVC controller. */
    private void spring(Sym type, List<Map<String, Object>> out) {
        ClassTree ct = (ClassTree) type.path.getLeaf();
        if (x.ann.find(ct.getModifiers().getAnnotations(), type.path, SPRING_CONTROLLER) == null) {
            return;
        }
        List<String> prefixes = List.of("");
        TreePath cm = x.ann.find(ct.getModifiers().getAnnotations(), type.path, SPRING_REQUEST_MAPPING);
        if (cm != null) {
            List<String> p = paths(cm);
            if (p != null && !p.isEmpty()) {
                prefixes = p;
            }
        }
        for (Sym m : type.members) {
            if (m.element.getKind() != ElementKind.METHOD) {
                continue;
            }
            MethodTree mt = (MethodTree) m.path.getLeaf();
            for (var a : mt.getModifiers().getAnnotations()) {
                TreePath ap = TreePath.getPath(m.path, a);
                if (ap == null) {
                    continue;
                }
                List<String> methods = null;
                for (String n : x.ann.names(a, ap)) {
                    if (SPRING_VERBS.containsKey(n)) {
                        methods = List.of(SPRING_VERBS.get(n));
                    } else if (SPRING_REQUEST_MAPPING.contains(n)) {
                        methods = Annotations.names(Annotations.argument(ap, "method"));
                        if (methods.isEmpty()) {
                            methods = List.of("ANY");
                        }
                    }
                }
                if (methods == null) {
                    continue;
                }
                List<String> paths = paths(ap);
                if (paths == null) {
                    continue;
                }
                if (paths.isEmpty()) {
                    paths = List.of("");
                }
                for (String prefix : prefixes) {
                    for (String path : paths) {
                        for (String verb : methods) {
                            out.add(http(verb, join(prefix, path), m, ap, "spring-mvc"));
                        }
                    }
                }
            }
        }
    }

    /** Reads a Spring mapping's paths from {@code value} or {@code path}; {@code null} when one has no known value. */
    private List<String> paths(TreePath ann) {
        TreePath arg = Annotations.argument(ann, "path");
        if (arg == null) {
            arg = Annotations.argument(ann, "value");
        }
        return x.ann.strings(arg);
    }

    /** Finds the resource methods of one JAX-RS root resource. */
    private void jaxrs(Sym type, List<Map<String, Object>> out) {
        ClassTree ct = (ClassTree) type.path.getLeaf();
        TreePath cp = x.ann.find(ct.getModifiers().getAnnotations(), type.path, JAXRS_PATH);
        if (cp == null) {
            return;
        }
        List<String> base = x.ann.strings(Annotations.argument(cp, "value"));
        if (base == null || base.size() != 1) {
            return;
        }
        for (Sym m : type.members) {
            if (m.element.getKind() != ElementKind.METHOD) {
                continue;
            }
            MethodTree mt = (MethodTree) m.path.getLeaf();
            String verb = null;
            TreePath verbPath = null;
            for (var a : mt.getModifiers().getAnnotations()) {
                TreePath ap = TreePath.getPath(m.path, a);
                for (String n : ap == null ? List.<String>of() : x.ann.names(a, ap)) {
                    if (JAXRS_VERBS.containsKey(n)) {
                        verb = JAXRS_VERBS.get(n);
                        verbPath = ap;
                    }
                }
            }
            if (verb == null) {
                continue;
            }
            String path = base.get(0);
            TreePath mp = x.ann.find(mt.getModifiers().getAnnotations(), m.path, JAXRS_PATH);
            if (mp != null) {
                List<String> sub = x.ann.strings(Annotations.argument(mp, "value"));
                if (sub == null || sub.size() != 1) {
                    continue;
                }
                path = join(path, sub.get(0));
            }
            out.add(http(verb, join("", path), m, verbPath, "jaxrs"));
        }
    }

    /** Finds the {@code main} method that the JDK 25 launcher would run in a class. */
    private void main(Sym type, List<Map<String, Object>> out) {
        Sym best = null;
        int bestRank = Integer.MAX_VALUE;
        for (Sym m : type.members) {
            if (m.element.getKind() != ElementKind.METHOD || !m.name.equals("main")) {
                continue;
            }
            ExecutableElement ex = (ExecutableElement) m.element;
            if (ex.getReturnType().getKind() != TypeKind.VOID || ex.getModifiers().contains(Modifier.PRIVATE)) {
                continue;
            }
            int params = ex.getParameters().size();
            if (params > 1 || (params == 1 && !stringArray(ex.getParameters().get(0).asType()))) {
                continue;
            }
            boolean isStatic = ex.getModifiers().contains(Modifier.STATIC);
            int rank = (isStatic ? 0 : 2) + (params == 1 ? 0 : 1);
            if (rank < bestRank) {
                best = m;
                bestRank = rank;
            }
        }
        if (best == null) {
            return;
        }
        Map<String, Object> e = new LinkedHashMap<>();
        e.put("id", "cli:" + type.name);
        e.put("kind", "cli");
        e.put("name", type.name);
        e.put("handler", best.id);
        e.put("registeredAt", registered(best, best.path));
        e.put("plugin", "java-main");
        out.add(e);
    }

    /** Reports whether a type is {@code String[]}. */
    private static boolean stringArray(TypeMirror t) {
        return t instanceof ArrayType a && a.getComponentType().toString().equals("java.lang.String");
    }

    /** Builds one HTTP entry point. */
    private Map<String, Object> http(String verb, String path, Sym handler, TreePath at, String plugin) {
        Map<String, Object> e = new LinkedHashMap<>();
        e.put("id", "http:" + verb + " " + path);
        e.put("kind", "http");
        e.put("name", verb + " " + path);
        e.put("method", verb);
        e.put("path", path);
        e.put("handler", handler.id);
        e.put("registeredAt", registered(handler, at));
        e.put("plugin", plugin);
        return e;
    }

    /** Builds a registration place: the file and line of a tree, without an end. */
    private Map<String, Object> registered(Sym s, TreePath at) {
        Map<String, Object> loc = new LinkedHashMap<>();
        loc.put("path", x.req.repoPath(s.file.abs));
        loc.put("line", Extractor.line(at.getCompilationUnit(), x.start(at.getCompilationUnit(), at.getLeaf())));
        return loc;
    }

    /**
     * Joins a prefix and a path with one slash, and starts the result with a
     * slash.
     *
     * @param prefix the class's path, such as {@code /books}
     * @param path the method's path, such as {@code {id}}
     * @return the whole path, such as {@code /books/{id}}
     */
    static String join(String prefix, String path) {
        String a = prefix.endsWith("/") ? prefix.substring(0, prefix.length() - 1) : prefix;
        String b = path.isEmpty() || path.startsWith("/") ? path : "/" + path;
        String j = a + b;
        if (j.isEmpty()) {
            return "/";
        }
        return j.startsWith("/") ? j : "/" + j;
    }
}
