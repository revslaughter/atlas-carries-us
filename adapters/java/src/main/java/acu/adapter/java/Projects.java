// Finds the Maven and Gradle projects under the root, the Java files of each,
// and which of those files hold tests. It reads build files as data only and
// never runs a build tool.

package acu.adapter.java;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Element;
import org.w3c.dom.Node;

/**
 * The projects and source files of one request (docs/plans/phase-6-java.md,
 * "What the adapter reads").
 */
final class Projects {
    /** Folders that hold build output or tools, never source. */
    static final Set<String> SKIP_DIRS = Set.of("target", "build", "out", "node_modules");

    /** The test globs that apply when the request names none. */
    static final List<String> DEFAULT_TESTS =
            List.of("**/src/test/**", "**/*Test.java", "**/*Tests.java", "**/*IT.java");

    /** One Maven or Gradle project, or the root without a build file. */
    static final class Project {
        /** The project's folder, relative to the root; empty for the root. */
        final String dir;

        /** The project's name: the artifactId, or a folder's name. */
        final String name;

        /** The word for the project: "Maven project", "Gradle project" or "project". */
        final String languageKind;

        /** The container ID, set once every project's name is known. */
        String id;

        /** Starts a project. */
        Project(String dir, String name, String languageKind) {
            this.dir = dir;
            this.name = name;
            this.languageKind = languageKind;
        }
    }

    /** One {@code .java} file that the adapter reads. */
    static final class SourceFile {
        /** The path relative to the root, with forward slashes. */
        final String rel;

        /** The absolute path. */
        final Path abs;

        /** The project the file belongs to. */
        final Project project;

        /** Whether the file holds tests, so that the map shows none of it. */
        final boolean test;

        /** Records one file. */
        SourceFile(String rel, Path abs, Project project, boolean test) {
            this.rel = rel;
            this.abs = abs;
            this.project = project;
            this.test = test;
        }
    }

    /** A source folder that a build file names. */
    private record Named(String dir, Project project, boolean test) {}

    /** Every project that owns a file, sorted by folder. */
    final List<Project> projects = new ArrayList<>();

    /** Every file to compile, sorted by path. */
    final List<SourceFile> files = new ArrayList<>();

    /** Each {@code module-info.java} that stays out of the compile, by path. */
    final List<String> moduleInfos = new ArrayList<>();

    /** The request. */
    private final Request req;

    /** Projects by folder, from the build files. */
    private final Map<String, Project> byDir = new TreeMap<>();

    /** The source folders that build files name. */
    private final List<Named> named = new ArrayList<>();

    /** The root's project when no build file covers a file. */
    private Project rootProject;

    /** Starts the search for one request. */
    private Projects(Request req) {
        this.req = req;
    }

    /**
     * Finds the projects and files of a request.
     *
     * @param req the request
     * @return the projects and files
     * @throws IOException when a folder cannot be read
     */
    static Projects find(Request req) throws IOException {
        Projects p = new Projects(req);
        p.run();
        return p;
    }

    /** Runs the search: build files first, then the files. */
    private void run() throws IOException {
        List<String> buildFiles = new ArrayList<>();
        List<String> javaFiles = new ArrayList<>();
        walk("", buildFiles, javaFiles);
        Map<String, String> pick = new TreeMap<>();
        for (String b : buildFiles) {
            String dir = parent(b);
            String file = b.substring(b.lastIndexOf('/') + 1);
            String had = pick.get(dir);
            if (had == null || file.equals("pom.xml") || (had.endsWith(".kts") && file.equals("build.gradle"))) {
                pick.put(dir, file);
            }
        }
        for (Map.Entry<String, String> e : pick.entrySet()) {
            readBuildFile(e.getKey(), e.getValue());
        }
        List<String> roots = req.optionList("sourceRoots");
        if (!roots.isEmpty()) {
            javaFiles = new ArrayList<>();
            for (String r : roots) {
                String rel = clean(r);
                if (rel == null || !Files.isDirectory(req.root().resolve(rel))) {
                    continue;
                }
                walk(rel, new ArrayList<>(), javaFiles);
            }
            javaFiles = new ArrayList<>(new java.util.TreeSet<>(javaFiles));
        }
        List<String> tests = req.tests().isEmpty() ? DEFAULT_TESTS : req.tests();
        Map<Project, Boolean> used = new LinkedHashMap<>();
        for (String rel : javaFiles) {
            if (!req.include().isEmpty() && !Glob.any(rel, req.include())) {
                continue;
            }
            if (!req.exclude().isEmpty() && Glob.any(rel, req.exclude())) {
                continue;
            }
            if (rel.equals("module-info.java") || rel.endsWith("/module-info.java")) {
                moduleInfos.add(req.repoPath(req.root().resolve(rel)));
                continue;
            }
            Named n = namedFolder(rel);
            Project owner = n != null ? n.project : nearest(rel);
            boolean test = Glob.any(rel, tests) || (n != null && n.test);
            files.add(new SourceFile(rel, req.root().resolve(rel), owner, test));
            used.put(owner, Boolean.TRUE);
        }
        projects.addAll(used.keySet());
        projects.sort(Comparator.comparing((Project x) -> x.dir));
        Map<String, Integer> seen = new TreeMap<>();
        for (Project x : projects) {
            int n = seen.merge(x.name, 1, Integer::sum);
            x.id = "java:mod:" + x.name + (n > 1 ? "@" + req.repoPath(req.root().resolve(x.dir)) : "");
        }
    }

    /**
     * Walks a folder under the root in sorted order and collects build files
     * and Java files, as root-relative paths.
     */
    private void walk(String rel, List<String> buildFiles, List<String> javaFiles) throws IOException {
        Path dir = rel.isEmpty() ? req.root() : req.root().resolve(rel);
        List<Path> entries = new ArrayList<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(dir)) {
            for (Path p : ds) {
                entries.add(p);
            }
        }
        entries.sort(Comparator.comparing(p -> p.getFileName().toString()));
        for (Path p : entries) {
            String name = p.getFileName().toString();
            String child = rel.isEmpty() ? name : rel + "/" + name;
            if (Files.isDirectory(p)) {
                if (name.startsWith(".") || SKIP_DIRS.contains(name)) {
                    continue;
                }
                if (!req.exclude().isEmpty() && Glob.any(child, req.exclude())) {
                    continue;
                }
                walk(child, buildFiles, javaFiles);
            } else if (name.endsWith(".java")) {
                javaFiles.add(child);
            } else if (name.equals("pom.xml") || name.equals("build.gradle") || name.equals("build.gradle.kts")) {
                buildFiles.add(child);
            }
        }
    }

    /** Returns the folder part of a relative path, or {@code ""}. */
    private static String parent(String rel) {
        int i = rel.lastIndexOf('/');
        return i < 0 ? "" : rel.substring(0, i);
    }

    /** Returns the last name of a path, or the root folder's name for {@code ""}. */
    private String folderName(String dir) {
        if (dir.isEmpty()) {
            Path f = req.root().getFileName();
            return f == null ? "root" : f.toString();
        }
        return dir.substring(dir.lastIndexOf('/') + 1);
    }

    /**
     * Turns a path that a build file or an option names into a root-relative
     * path, or {@code null} when it leaves the root.
     */
    private String clean(String path) {
        Path p = req.root().resolve(path).normalize();
        if (!p.startsWith(req.root())) {
            return null;
        }
        return req.root().relativize(p).toString().replace('\\', '/');
    }

    /** Reads one build file and records its project and source folders. */
    private void readBuildFile(String dir, String file) {
        Path path = req.root().resolve(dir.isEmpty() ? file : dir + "/" + file);
        if (file.equals("pom.xml")) {
            Element pom = readXml(path);
            String name = pom == null ? null : child(pom, "artifactId");
            Project p = new Project(dir, name == null || name.isBlank() ? folderName(dir) : name.trim(), "Maven project");
            byDir.put(dir, p);
            Element build = pom == null ? null : childElement(pom, "build");
            if (build != null) {
                addNamed(dir, child(build, "sourceDirectory"), p, false);
                addNamed(dir, child(build, "testSourceDirectory"), p, true);
            }
            return;
        }
        String text = readText(path);
        Project p = new Project(dir, gradleName(dir), "Gradle project");
        byDir.put(dir, p);
        for (Map.Entry<String, Boolean> e : gradleFolders(text).entrySet()) {
            addNamed(dir, e.getKey(), p, e.getValue());
        }
    }

    /** Records a source folder that a build file names, relative to its project. */
    private void addNamed(String dir, String folder, Project p, boolean test) {
        if (folder == null || folder.isBlank()) {
            return;
        }
        String f = folder.trim().replace("${project.basedir}/", "").replace("${basedir}/", "");
        if (f.contains("${")) {
            return;
        }
        String rel = clean(dir.isEmpty() ? f : dir + "/" + f);
        if (rel != null && !rel.isEmpty()) {
            named.add(new Named(rel, p, test));
        }
    }

    /** Names a Gradle project from a settings file beside it, else its folder. */
    private String gradleName(String dir) {
        for (String s : List.of("settings.gradle", "settings.gradle.kts")) {
            Path path = req.root().resolve(dir.isEmpty() ? s : dir + "/" + s);
            if (Files.isRegularFile(path)) {
                Matcher m = Pattern.compile("rootProject\\.name\\s*=\\s*[\"']([^\"']+)[\"']")
                        .matcher(readText(path));
                if (m.find()) {
                    return m.group(1);
                }
            }
        }
        return folderName(dir);
    }

    /**
     * Reads the folders that a Gradle file names with {@code srcDir} and
     * {@code srcDirs}, as text. A folder inside a block whose name holds
     * "test" counts as a test folder.
     *
     * @param text the build file
     * @return each folder, with {@code true} for a test folder, in order
     */
    static Map<String, Boolean> gradleFolders(String text) {
        Map<String, Boolean> out = new LinkedHashMap<>();
        Deque<String> blocks = new ArrayDeque<>();
        String lastWord = "";
        int i = 0;
        int n = text.length();
        while (i < n) {
            char c = text.charAt(i);
            if (c == '/' && i + 1 < n && text.charAt(i + 1) == '/') {
                while (i < n && text.charAt(i) != '\n') {
                    i++;
                }
            } else if (c == '/' && i + 1 < n && text.charAt(i + 1) == '*') {
                int end = text.indexOf("*/", i + 2);
                i = end < 0 ? n : end + 2;
            } else if (c == '"' || c == '\'') {
                int end = text.indexOf(c, i + 1);
                i = end < 0 ? n : end + 1;
            } else if (c == '{') {
                blocks.push(lastWord);
                i++;
            } else if (c == '}') {
                if (!blocks.isEmpty()) {
                    blocks.pop();
                }
                i++;
            } else if (Character.isJavaIdentifierStart(c)) {
                int s = i;
                while (i < n && Character.isJavaIdentifierPart(text.charAt(i))) {
                    i++;
                }
                lastWord = text.substring(s, i);
                if (lastWord.equals("srcDir") || lastWord.equals("srcDirs")) {
                    boolean test = blocks.stream().anyMatch(b -> b.toLowerCase(java.util.Locale.ROOT).contains("test"));
                    i = strings(text, i, out, test);
                }
            } else {
                i++;
            }
        }
        return out;
    }

    /**
     * Collects the string literals of one {@code srcDir} statement, which ends
     * at the line's end outside brackets.
     */
    private static int strings(String text, int i, Map<String, Boolean> out, boolean test) {
        int depth = 0;
        int n = text.length();
        while (i < n) {
            char c = text.charAt(i);
            if (c == '(' || c == '[') {
                depth++;
            } else if (c == ')' || c == ']') {
                depth--;
                if (depth <= 0) {
                    return i + 1;
                }
            } else if ((c == '\n' || c == '}' || c == ';') && depth <= 0) {
                return i;
            } else if (c == '"' || c == '\'') {
                int end = text.indexOf(c, i + 1);
                if (end < 0) {
                    return n;
                }
                out.putIfAbsent(text.substring(i + 1, end), test);
                i = end;
            }
            i++;
        }
        return n;
    }

    /** Finds the deepest source folder that a build file names above a file. */
    private Named namedFolder(String rel) {
        Named best = null;
        for (Named n : named) {
            if (rel.startsWith(n.dir + "/") && (best == null || n.dir.length() > best.dir.length())) {
                best = n;
            }
        }
        return best;
    }

    /** Finds the nearest project above a file, or the root's project. */
    private Project nearest(String rel) {
        String dir = parent(rel);
        while (true) {
            Project p = byDir.get(dir);
            if (p != null) {
                return p;
            }
            if (dir.isEmpty()) {
                break;
            }
            dir = parent(dir);
        }
        if (rootProject == null) {
            rootProject = new Project("", folderName(""), "project");
        }
        return rootProject;
    }

    /** Reads a file as UTF-8 text, or an empty text when it cannot. */
    private static String readText(Path p) {
        try {
            return Files.readString(p, StandardCharsets.UTF_8);
        } catch (IOException | java.io.UncheckedIOException e) {
            return "";
        }
    }

    /** Parses an XML file without DTDs or outside entities, or returns {@code null}. */
    private static Element readXml(Path p) {
        try (InputStream in = Files.newInputStream(p)) {
            DocumentBuilderFactory f = DocumentBuilderFactory.newInstance();
            f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            f.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
            f.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "");
            f.setAttribute(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "");
            f.setExpandEntityReferences(false);
            DocumentBuilder b = f.newDocumentBuilder();
            b.setErrorHandler(null);
            return b.parse(in).getDocumentElement();
        } catch (Exception e) {
            return null;
        }
    }

    /** Returns the first child element with a name, or {@code null}. */
    private static Element childElement(Element parent, String name) {
        for (Node n = parent.getFirstChild(); n != null; n = n.getNextSibling()) {
            if (n instanceof Element e && name.equals(e.getTagName())) {
                return e;
            }
        }
        return null;
    }

    /** Returns the text of the first child element with a name, or {@code null}. */
    private static String child(Element parent, String name) {
        Element e = childElement(parent, name);
        return e == null ? null : e.getTextContent();
    }
}
