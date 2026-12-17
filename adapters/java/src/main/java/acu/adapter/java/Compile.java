// Runs javac over every file of a request, through the Compiler Tree API:
// parse, then analyze, and never generate. It keeps the syntax trees and the
// tools that read them.

package acu.adapter.java;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.DocTrees;
import com.sun.source.util.JavacTask;
import java.io.File;
import java.io.IOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeSet;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;
import javax.tools.Diagnostic;
import javax.tools.DiagnosticListener;
import javax.tools.JavaCompiler;
import javax.tools.JavaFileObject;
import javax.tools.StandardJavaFileManager;
import javax.tools.StandardLocation;
import javax.tools.ToolProvider;

/** One javac run and what it found: the trees, the elements and the errors. */
final class Compile {
    /** The task that holds the compiler's state. */
    final JavacTask task;

    /** Reads trees, elements and doc comments. */
    final DocTrees trees;

    /** Answers questions about elements. */
    final Elements elements;

    /** Answers questions about types. */
    final Types types;

    /** Each compilation unit with its file, in the order of the files. */
    final Map<CompilationUnitTree, Projects.SourceFile> units = new java.util.LinkedHashMap<>();

    /** The number of names that javac could not resolve. */
    int unresolved;

    /** Files with a syntax error, as repository paths. */
    final TreeSet<String> syntaxErrors = new TreeSet<>();

    /** Holds the results of a run. */
    private Compile(JavacTask task) {
        this.task = task;
        this.trees = DocTrees.instance(task);
        this.elements = task.getElements();
        this.types = task.getTypes();
    }

    /**
     * Compiles every file of a request and attributes the trees.
     *
     * @param req the request, for the options {@code classpath},
     *     {@code classpathFile}, {@code sourcepath} and {@code release}
     * @param projects the files to compile
     * @return the run
     * @throws IOException when the class path file cannot be read
     */
    static Compile run(Request req, Projects projects) throws IOException {
        JavaCompiler javac = ToolProvider.getSystemJavaCompiler();
        if (javac == null) {
            throw new IllegalStateException("this Java runtime has no javac; run the adapter with a JDK 25");
        }
        Map<URI, Projects.SourceFile> byUri = new HashMap<>();
        Counter counter = new Counter(req);
        StandardJavaFileManager fm = javac.getStandardFileManager(counter, Locale.ROOT, StandardCharsets.UTF_8);
        fm.setLocation(StandardLocation.CLASS_PATH, classPath(req));
        fm.setLocation(StandardLocation.SOURCE_PATH, folders(req, req.optionList("sourcepath")));
        List<JavaFileObject> sources = new ArrayList<>();
        for (Projects.SourceFile f : projects.files) {
            for (JavaFileObject o : fm.getJavaFileObjects(f.abs.toFile())) {
                sources.add(o);
                byUri.put(o.toUri().normalize(), f);
            }
        }
        List<String> options = new ArrayList<>(List.of(
                "-proc:none", "-implicit:none", "-nowarn", "-Xlint:none",
                "-Xmaxerrs", "1000000", "-XDshould-stop.ifError=FLOW", "-encoding", "UTF-8"));
        String release = req.optionText("release");
        if (release != null) {
            options.add("--release");
            options.add(release);
        }
        JavacTask task = (JavacTask) javac.getTask(null, fm, counter, options, null, sources);
        Compile c = new Compile(task);
        counter.into = c;
        counter.parsing = true;
        Iterable<? extends CompilationUnitTree> parsed = task.parse();
        counter.parsing = false;
        task.analyze();
        for (CompilationUnitTree cu : parsed) {
            Projects.SourceFile f = byUri.get(cu.getSourceFile().toUri().normalize());
            if (f != null) {
                c.units.put(cu, f);
            }
        }
        return c;
    }

    /** Reads the class path from the options {@code classpath} and {@code classpathFile}. */
    private static List<File> classPath(Request req) throws IOException {
        List<String> entries = new ArrayList<>(req.optionList("classpath"));
        String file = req.optionText("classpathFile");
        if (file != null) {
            Path p = req.root().resolve(file);
            String text = Files.readString(p, StandardCharsets.UTF_8);
            for (String line : text.split("\\R")) {
                for (String part : line.split(java.util.regex.Pattern.quote(File.pathSeparator))) {
                    if (!part.isBlank()) {
                        entries.add(part.trim());
                    }
                }
            }
        }
        return folders(req, entries);
    }

    /** Turns root-relative or absolute paths into files. */
    private static List<File> folders(Request req, List<String> paths) {
        List<File> out = new ArrayList<>();
        for (String s : paths) {
            out.add(req.root().resolve(s).normalize().toFile());
        }
        return out;
    }

    /** Counts javac's errors as they arrive, and drops its other messages. */
    private static final class Counter implements DiagnosticListener<JavaFileObject> {
        /** The request, for repository paths. */
        private final Request req;

        /** The run that receives the counts. */
        Compile into;

        /** Whether javac still parses, so that an error counts as a syntax error. */
        boolean parsing;

        /** Starts a counter. */
        Counter(Request req) {
            this.req = req;
        }

        /** Counts one message. */
        @Override
        public void report(Diagnostic<? extends JavaFileObject> d) {
            if (d.getKind() != Diagnostic.Kind.ERROR || into == null) {
                return;
            }
            String code = d.getCode() == null ? "" : d.getCode();
            if (parsing && d.getSource() != null) {
                into.syntaxErrors.add(req.repoPath(Path.of(d.getSource().toUri())));
            } else if (code.startsWith("compiler.err.cant.resolve") || code.equals("compiler.err.doesnt.exist")) {
                into.unresolved++;
            }
        }
    }
}
