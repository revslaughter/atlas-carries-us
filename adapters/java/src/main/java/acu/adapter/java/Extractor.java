// Turns one javac run into an Atlas Carries Us document: the containers, the
// symbols with their IDs, docs and signatures, the edges, the tests and the
// entry points, every list sorted.

package acu.adapter.java;

import com.sun.source.tree.AnnotationTree;
import com.sun.source.tree.BlockTree;
import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.ModifiersTree;
import com.sun.source.tree.Tree;
import com.sun.source.tree.TypeParameterTree;
import com.sun.source.tree.VariableTree;
import com.sun.source.util.SourcePositions;
import com.sun.source.util.TreePath;
import java.io.IOException;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import javax.lang.model.element.Element;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.PackageElement;
import javax.lang.model.element.TypeElement;
import javax.lang.model.element.VariableElement;
import javax.lang.model.type.ArrayType;
import javax.lang.model.type.DeclaredType;
import javax.lang.model.type.IntersectionType;
import javax.lang.model.type.TypeKind;
import javax.lang.model.type.TypeMirror;
import javax.lang.model.type.TypeVariable;
import javax.lang.model.type.UnionType;
import javax.lang.model.type.WildcardType;
import javax.lang.model.util.Elements;

/** Builds the document for one request. */
final class Extractor {
    /** The program's name, for messages and {@code meta.tool}. */
    static final String NAME = "acu-adapter-java";

    /** The adapter's version. */
    static final String VERSION = "0.1.0";

    /** The limits of every run, in plain words; the notes and the help text list them. */
    static final List<String> LIMITS = List.of(
            "Without the project's dependencies on the class path (the options classpath or classpathFile), edges to"
                    + " framework and library types drop out; edges between the project's own types stay.",
            "A call through an interface or a base class points at that type's method; the viewer follows implements,"
                    + " extends and overrides edges.",
            "Calls in static initializers, and in field initializers of a class without an explicit constructor, make"
                    + " no edge.",
            "Annotation processors do not run, so Lombok, MapStruct and kin add no members.",
            "Reflection, dependency injection and proxies hide what code runs; the map shows only the calls that the"
                    + " code writes.",
            "A method's ID holds its parameter types only when an overload shares its name, so adding an overload"
                    + " changes the ID of the method that had none.",
            "Lambdas, anonymous classes and local classes make no symbols; their calls count for the member around"
                    + " them.");

    /** Annotation processors whose annotations the notes name, by package prefix. */
    private static final List<String> PROCESSORS =
            List.of("lombok.", "org.mapstruct.", "com.google.auto.value.", "org.immutables.", "dagger.");

    /** Supertypes that {@code satisfies} leaves out. */
    private static final Set<String> PLAIN_SUPERTYPES = Set.of("java.lang.Object", "java.lang.Enum", "java.lang.Record");

    /** Position of a tree that javac made itself. */
    static final long NOPOS = -1;

    /** The request. */
    final Request req;

    /** The projects and files. */
    final Projects projects;

    /** The javac run. */
    final Compile c;

    /** Reads annotations. */
    final Annotations ann;

    /** Containers by ID. */
    final Map<String, Map<String, Object>> containers = new TreeMap<>();

    /** Every symbol, in declaration order. */
    final List<Sym> syms = new ArrayList<>();

    /** Symbols by their javac element. */
    final Map<Element, Sym> byElement = new HashMap<>();

    /** Edges by from, to and kind: the first line (0 for none) and the count. */
    private final Map<List<String>, int[]> edges = new HashMap<>();

    /** Test uses by symbol ID. */
    final Map<String, Map<String, Map<String, Object>>> tests = new TreeMap<>();

    /** Outside packages that each package imports. */
    final Map<String, Set<String>> external = new TreeMap<>();

    /** The projects of each package, for the note on split packages. */
    private final Map<String, Set<String>> packageProjects = new TreeMap<>();

    /** Classes that a second file declares again, for a note. */
    private final Set<String> duplicates = new TreeSet<>();

    /** Annotations of annotation processors in use, for a note. */
    private final Set<String> processors = new TreeSet<>();

    /** The package-info files, whose docs go to their packages. */
    private final List<TreePath> packageInfos = new ArrayList<>();

    /** Source texts by compilation unit. */
    private final Map<CompilationUnitTree, String> sources = new HashMap<>();

    /** Builds an extractor over one javac run. */
    private Extractor(Request req, Projects projects, Compile c) {
        this.req = req;
        this.projects = projects;
        this.c = c;
        this.ann = new Annotations(c);
    }

    /**
     * Reads the code of one request and returns its document.
     *
     * @param req the request
     * @return the document, with an empty {@code meta.generated}
     * @throws IOException when a folder or file cannot be read
     * @throws Plugins.UnknownPlugin when the request names an unknown plugin
     */
    static Map<String, Object> extract(Request req) throws IOException {
        Plugins.check(req.plugins());
        Projects projects = Projects.find(req);
        Compile c = Compile.run(req, projects);
        Extractor x = new Extractor(req, projects, c);
        return x.run();
    }

    /** Runs every step and assembles the document. */
    private Map<String, Object> run() {
        List<Map.Entry<CompilationUnitTree, Projects.SourceFile>> units = new ArrayList<>(c.units.entrySet());
        units.sort(Comparator.comparing(e -> e.getValue().rel));
        for (Map.Entry<CompilationUnitTree, Projects.SourceFile> e : units) {
            if (!e.getValue().test) {
                declare(e.getKey(), e.getValue());
            }
        }
        assignIds();
        for (Sym s : syms) {
            details(s);
        }
        Docs docs = new Docs(this);
        for (TreePath p : packageInfos) {
            Element pe = c.trees.getElement(p);
            if (pe instanceof PackageElement pkg) {
                Map<String, Object> doc = docs.of(p, pe);
                Map<String, Object> cont = containers.get(packageId(pkg.getQualifiedName().toString()));
                if (doc != null && cont != null) {
                    cont.put("doc", doc);
                    reorder(cont);
                }
            }
        }
        for (Sym s : syms) {
            s.doc = docs.of(s.path, s.element);
        }
        for (Sym s : syms) {
            typeEdges(s);
        }
        for (Sym s : syms) {
            if (s.doc == null && s.element.getKind() == ElementKind.METHOD) {
                s.doc = inheritedDoc(s);
            }
        }
        for (Map.Entry<CompilationUnitTree, Projects.SourceFile> e : units) {
            if (e.getValue().test) {
                new TestFinder(this, e.getValue()).scan(new TreePath(e.getKey()), null);
            } else {
                new Bodies(this, e.getValue()).scan(new TreePath(e.getKey()), null);
            }
        }
        List<Map<String, Object>> entryPoints = new Plugins(this).run(req.plugins());
        return document(entryPoints);
    }

    // ---------------------------------------------------------------------
    // Declarations.

    /** Returns a package's unit name: its qualified name, or {@code (default)}. */
    static String unitName(CompilationUnitTree cu) {
        return cu.getPackageName() == null ? "(default)" : cu.getPackageName().toString();
    }

    /** Returns a package's container ID. */
    static String packageId(String pkg) {
        return "java:pkg:" + (pkg.isEmpty() ? "(default)" : pkg);
    }

    /** Records the containers of one file and declares its types. */
    private void declare(CompilationUnitTree cu, Projects.SourceFile f) {
        Projects.Project p = f.project;
        String path = req.repoPath(f.abs);
        containers.computeIfAbsent(p.id, id -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", id);
            m.put("kind", "module");
            m.put("languageKind", p.languageKind);
            m.put("name", p.name);
            m.put("path", req.repoPath(req.root().resolve(p.dir)));
            m.put("language", "java");
            return m;
        });
        String unit = unitName(cu);
        String pkgId = packageId(unit);
        containers.computeIfAbsent(pkgId, id -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", id);
            m.put("kind", "package");
            m.put("languageKind", "package");
            m.put("name", unit);
            m.put("path", req.repoPath(f.abs.getParent()));
            m.put("parent", p.id);
            m.put("language", "java");
            m.put("unit", true);
            return m;
        });
        packageProjects.computeIfAbsent(unit, k -> new TreeSet<>()).add(p.name);
        Map<String, Object> file = new LinkedHashMap<>();
        file.put("id", "java:file:" + path);
        file.put("kind", "file");
        file.put("languageKind", "file");
        file.put("name", f.abs.getFileName().toString());
        file.put("path", path);
        file.put("parent", pkgId);
        file.put("language", "java");
        String fileDoc = fileComment(cu, f.abs.getFileName().toString().equals("package-info.java"));
        if (fileDoc != null) {
            file.put("doc", FileComment.doc(fileDoc));
        }
        containers.put((String) file.get("id"), file);
        TreePath cuPath = new TreePath(cu);
        if (cu.getPackage() != null && f.abs.getFileName().toString().equals("package-info.java")) {
            packageInfos.add(new TreePath(cuPath, cu.getPackage()));
        }
        for (Tree t : cu.getTypeDecls()) {
            if (t instanceof ClassTree) {
                declareType(new TreePath(cuPath, t), null, f, unit);
            }
        }
    }

    /**
     * Returns the text of the comment that describes a file, above its first
     * token, or {@code null} when it has none (see {@link FileComment}).
     *
     * @param cu the file
     * @param packageInfo whether the file holds its package's doc
     * @return the comment's text
     */
    private String fileComment(CompilationUnitTree cu, boolean packageInfo) {
        long first = Long.MAX_VALUE;
        boolean typeFirst = false;
        List<Tree> heads = new ArrayList<>();
        if (cu.getPackage() != null) {
            heads.add(cu.getPackage());
            heads.addAll(cu.getPackage().getAnnotations());
        }
        heads.addAll(cu.getImports());
        for (Tree h : heads) {
            long p = start(cu, h);
            if (p >= 0 && p < first) {
                first = p;
            }
        }
        for (Tree t : cu.getTypeDecls()) {
            long p = start(cu, t);
            if (p < 0 && t instanceof ClassTree ct) {
                for (Tree m : ct.getMembers()) {
                    long q = start(cu, m);
                    if (q >= 0 && (p < 0 || q < p)) {
                        p = q;
                    }
                }
            }
            if (p >= 0 && p < first) {
                first = p;
                typeFirst = true;
            }
        }
        String src = source(cu);
        return FileComment.text(src, first == Long.MAX_VALUE ? src.length() : (int) first, typeFirst, packageInfo);
    }

    /** Declares one type and its members. */
    private void declareType(TreePath tp, Sym owner, Projects.SourceFile f, String unit) {
        ClassTree ct = (ClassTree) tp.getLeaf();
        Element e = c.trees.getElement(tp);
        if (!(e instanceof TypeElement te)) {
            return;
        }
        TreePath decl = c.trees.getPath(e);
        if (decl == null || decl.getCompilationUnit() != tp.getCompilationUnit()) {
            duplicates.add(te.getQualifiedName() + " (" + req.repoPath(f.abs) + ")");
            return;
        }
        Sym s = new Sym(e, tp, f, owner, unit);
        s.name = ct.getSimpleName().toString();
        s.pathInUnit = owner == null ? s.name : owner.pathInUnit + "." + s.name;
        boolean implicit = owner == null && end(tp.getCompilationUnit(), ct) == NOPOS;
        switch (e.getKind()) {
            case RECORD -> kind(s, "class", "record");
            case INTERFACE -> kind(s, "interface", "interface");
            case ANNOTATION_TYPE -> kind(s, "interface", "annotation type");
            case ENUM -> kind(s, "enum", "enum");
            default -> kind(s, "class", implicit ? "implicit class" : "class");
        }
        add(s);
        for (Tree m : ct.getMembers()) {
            TreePath mp = new TreePath(tp, m);
            if (m instanceof ClassTree) {
                declareType(mp, s, f, unit);
            } else if (m instanceof MethodTree mt) {
                declareMethod(mp, mt, s, f, unit);
            } else if (m instanceof VariableTree) {
                declareField(mp, s, f, unit);
            }
        }
    }

    /** Declares one method or constructor that the code writes. */
    private void declareMethod(TreePath mp, MethodTree mt, Sym owner, Projects.SourceFile f, String unit) {
        Element me = c.trees.getElement(mp);
        if (!(me instanceof ExecutableElement)
                || c.elements.getOrigin(me) != Elements.Origin.EXPLICIT
                || end(mp.getCompilationUnit(), mt) == NOPOS) {
            return;
        }
        Sym s = new Sym(me, mp, f, owner, unit);
        if (me.getKind() == ElementKind.CONSTRUCTOR) {
            s.name = owner.name;
            kind(s, "constructor", compact(mp, mt) ? "compact constructor" : "constructor");
        } else {
            s.name = mt.getName().toString();
            kind(s, "method", owner.element.getKind() == ElementKind.ANNOTATION_TYPE ? "annotation element" : "method");
        }
        add(s);
        owner.members.add(s);
    }

    /** Declares one field, enum constant or record component. */
    private void declareField(TreePath vp, Sym owner, Projects.SourceFile f, String unit) {
        Element ve = c.trees.getElement(vp);
        if (ve == null || (ve.getKind() != ElementKind.FIELD && ve.getKind() != ElementKind.ENUM_CONSTANT)) {
            return;
        }
        Sym s = new Sym(ve, vp, f, owner, unit);
        s.name = ve.getSimpleName().toString();
        Set<Modifier> mods = ve.getModifiers();
        ElementKind ok = owner.element.getKind();
        if (ve.getKind() == ElementKind.ENUM_CONSTANT) {
            kind(s, "constant", "enum constant");
        } else if (ok == ElementKind.RECORD && !mods.contains(Modifier.STATIC)) {
            kind(s, "field", "record component");
        } else if (mods.contains(Modifier.STATIC) && mods.contains(Modifier.FINAL)) {
            kind(s, "constant", "constant");
        } else {
            kind(s, "field", "field");
        }
        add(s);
        owner.members.add(s);
    }

    /** Reports whether a constructor takes the compact form, without a parameter list. */
    private boolean compact(TreePath mp, MethodTree mt) {
        CompilationUnitTree cu = mp.getCompilationUnit();
        long from = end(cu, mt.getModifiers());
        if (from == NOPOS) {
            from = start(cu, mt);
        }
        long to = mt.getBody() == null ? end(cu, mt) : start(cu, mt.getBody());
        return from >= 0 && to > from && source(cu).substring((int) from, (int) to).indexOf('(') < 0;
    }

    /** Sets a symbol's kind and Java's word for it. */
    private static void kind(Sym s, String kind, String languageKind) {
        s.kind = kind;
        s.languageKind = languageKind;
    }

    /** Records a symbol. */
    private void add(Sym s) {
        syms.add(s);
        byElement.put(s.element, s);
    }

    // ---------------------------------------------------------------------
    // IDs.

    /** Gives every symbol its ID: qualified names, overloads, then duplicates. */
    private void assignIds() {
        for (Sym t : syms) {
            if (!(t.element instanceof TypeElement)) {
                continue;
            }
            Map<String, Integer> counts = new HashMap<>();
            for (Sym m : t.members) {
                if (m.element instanceof ExecutableElement) {
                    counts.merge(memberName(m), 1, Integer::sum);
                }
            }
            for (Sym m : t.members) {
                if (m.element instanceof TypeElement) {
                    continue;
                }
                String n = memberName(m);
                String path = t.pathInUnit + "." + n;
                if (m.element instanceof ExecutableElement ex && counts.getOrDefault(n, 0) > 1) {
                    path += "(" + erasedParams(ex) + ")";
                }
                m.pathInUnit = path;
            }
        }
        Map<String, List<Sym>> byId = new HashMap<>();
        for (Sym s : syms) {
            s.id = "java:" + s.unit + "#" + s.pathInUnit;
            byId.computeIfAbsent(s.id, k -> new ArrayList<>()).add(s);
        }
        for (List<Sym> same : byId.values()) {
            if (same.size() < 2) {
                continue;
            }
            same.sort(Comparator.comparing((Sym s) -> s.file.rel).thenComparingInt(s -> line(s.cu(), start(s.cu(), s.path.getLeaf()))));
            for (int i = 1; i < same.size(); i++) {
                Sym s = same.get(i);
                s.id += "@" + req.repoPath(s.file.abs) + ":" + line(s.cu(), start(s.cu(), s.path.getLeaf()));
            }
        }
    }

    /** Returns a member's name in its path: {@code <init>} for a constructor. */
    private static String memberName(Sym m) {
        return m.element.getKind() == ElementKind.CONSTRUCTOR ? "<init>" : m.element.getSimpleName().toString();
    }

    /** Lists a callable's erased parameter types by simple name, as Javadoc's anchors do. */
    private String erasedParams(ExecutableElement ex) {
        List<String> out = new ArrayList<>();
        List<? extends VariableElement> ps = ex.getParameters();
        for (int i = 0; i < ps.size(); i++) {
            TypeMirror t = c.types.erasure(ps.get(i).asType());
            String s = simpleName(t);
            if (ex.isVarArgs() && i == ps.size() - 1 && s.endsWith("[]")) {
                s = s.substring(0, s.length() - 2) + "...";
            }
            out.add(s);
        }
        return String.join(",", out);
    }

    /** Names a type by its simple name, with {@code []} for arrays. */
    private String simpleName(TypeMirror t) {
        if (t instanceof ArrayType a) {
            return simpleName(a.getComponentType()) + "[]";
        }
        if (t instanceof DeclaredType d) {
            return d.asElement().getSimpleName().toString();
        }
        String s = t.toString();
        return s.substring(s.lastIndexOf('.') + 1);
    }

    // ---------------------------------------------------------------------
    // Details.

    /** Fills a symbol's location, visibility, signature, type, modifiers and annotations. */
    private void details(Sym s) {
        CompilationUnitTree cu = s.cu();
        Tree t = s.path.getLeaf();
        s.line = line(cu, start(cu, t));
        long e = end(cu, t);
        s.endLine = e == NOPOS ? s.line : line(cu, e);
        s.exported = exportedSelf(s) && (s.owner == null || s.owner.exported);
        ModifiersTree mods = null;
        if (t instanceof ClassTree ct) {
            mods = ct.getModifiers();
            if (!ct.getTypeParameters().isEmpty()) {
                s.extra.put("typeParams", typeParams(cu, ct.getTypeParameters()));
            }
        } else if (t instanceof MethodTree mt) {
            mods = mt.getModifiers();
            s.extra.put("signature", signature(s, mt));
        } else if (t instanceof VariableTree vt) {
            mods = vt.getModifiers();
            if (s.element.getKind() != ElementKind.ENUM_CONSTANT) {
                Map<String, Object> type = new LinkedHashMap<>();
                type.put("text", typeText(cu, vt.getType(), s.element.asType()));
                List<String> refs = refs(s.element.asType());
                if (!refs.isEmpty()) {
                    type.put("refs", refs);
                }
                s.extra.put("type", type);
            }
            if (s.element instanceof VariableElement ve && ve.getConstantValue() != null) {
                s.extra.put("value", constant(ve.getConstantValue()));
            }
        }
        if (mods != null) {
            List<String> words = new ArrayList<>();
            for (Modifier m : new TreeSet<>(mods.getFlags())) {
                words.add(m.toString());
            }
            if (!words.isEmpty() && !"implicit class".equals(s.languageKind)) {
                s.extra.put("modifiers", words);
            }
            List<String> anns = new ArrayList<>();
            for (AnnotationTree a : mods.getAnnotations()) {
                anns.add(text(cu, a));
                TreePath ap = TreePath.getPath(s.path, a);
                if (ap != null) {
                    for (String n : ann.names(a, ap)) {
                        for (String pre : PROCESSORS) {
                            if (n.startsWith(pre)) {
                                processors.add(n);
                            }
                        }
                    }
                }
            }
            if (!anns.isEmpty()) {
                s.extra.put("annotations", anns);
            }
        }
        if (t instanceof ClassTree ct) {
            List<String> sat = new ArrayList<>();
            List<Tree> supers = new ArrayList<>();
            if (ct.getExtendsClause() != null) {
                supers.add(ct.getExtendsClause());
            }
            supers.addAll(ct.getImplementsClause());
            for (Tree st : supers) {
                TypeMirror tm = c.trees.getTypeMirror(new TreePath(s.path, st));
                Element se = tm == null ? null : c.types.asElement(tm);
                if (se != null && byElement.containsKey(se)) {
                    continue;
                }
                if (se instanceof TypeElement ste && PLAIN_SUPERTYPES.contains(ste.getQualifiedName().toString())) {
                    continue;
                }
                sat.add(text(cu, st));
            }
            if (!sat.isEmpty()) {
                s.extra.put("satisfies", sat);
            }
        }
    }

    /** Reports whether a symbol's own modifiers let another package use it. */
    private boolean exportedSelf(Sym s) {
        if ("record component".equals(s.languageKind) || s.element.getKind() == ElementKind.ENUM_CONSTANT) {
            return true;
        }
        Set<Modifier> m = s.element.getModifiers();
        if (m.contains(Modifier.PUBLIC)) {
            return true;
        }
        if (m.contains(Modifier.PROTECTED) && s.owner != null) {
            Element o = s.owner.element;
            Set<Modifier> om = o.getModifiers();
            return o.getKind() == ElementKind.CLASS && !om.contains(Modifier.FINAL) && !om.contains(Modifier.SEALED);
        }
        return false;
    }

    /** Writes type parameters as written, in angle brackets. */
    private String typeParams(CompilationUnitTree cu, List<? extends TypeParameterTree> tps) {
        List<String> parts = new ArrayList<>();
        for (TypeParameterTree tp : tps) {
            parts.add(text(cu, tp));
        }
        return "<" + String.join(", ", parts) + ">";
    }

    /** Builds a callable's signature from its tree, with type refs. */
    private Map<String, Object> signature(Sym s, MethodTree mt) {
        CompilationUnitTree cu = s.cu();
        ExecutableElement ex = (ExecutableElement) s.element;
        Map<String, Object> sig = new LinkedHashMap<>();
        if (!mt.getTypeParameters().isEmpty()) {
            sig.put("typeParams", typeParams(cu, mt.getTypeParameters()));
        }
        List<Object> params = new ArrayList<>();
        List<? extends VariableElement> pe = ex.getParameters();
        for (int i = 0; i < pe.size(); i++) {
            VariableElement p = pe.get(i);
            Tree typeTree = i < mt.getParameters().size() ? mt.getParameters().get(i).getType() : null;
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("name", p.getSimpleName().toString());
            m.put("type", typeText(cu, typeTree, p.asType()));
            List<String> refs = refs(p.asType());
            if (!refs.isEmpty()) {
                m.put("refs", refs);
            }
            if (ex.isVarArgs() && i == pe.size() - 1) {
                m.put("rest", true);
            }
            params.add(m);
        }
        sig.put("params", params);
        List<Object> results = new ArrayList<>();
        if (ex.getKind() == ElementKind.METHOD && ex.getReturnType().getKind() != TypeKind.VOID) {
            Map<String, Object> r = new LinkedHashMap<>();
            r.put("type", typeText(cu, mt.getReturnType(), ex.getReturnType()));
            List<String> refs = refs(ex.getReturnType());
            if (!refs.isEmpty()) {
                r.put("refs", refs);
            }
            results.add(r);
        }
        sig.put("results", results);
        sig.put("text", header(cu, mt));
        return sig;
    }

    /** Writes a declaration's head as written: no annotations, no body. */
    private String header(CompilationUnitTree cu, MethodTree mt) {
        List<? extends AnnotationTree> anns = mt.getModifiers().getAnnotations();
        long from = anns.isEmpty() ? start(cu, mt) : end(cu, anns.get(anns.size() - 1));
        long to = mt.getBody() != null ? start(cu, mt.getBody()) : end(cu, mt);
        if (from < 0 || to <= from) {
            return mt.getName().toString();
        }
        String h = collapse(source(cu).substring((int) from, (int) to)).trim();
        while (h.endsWith(";")) {
            h = h.substring(0, h.length() - 1).trim();
        }
        return h;
    }

    /** Writes a type as written, or as javac prints it when the tree has no place in the source. */
    private String typeText(CompilationUnitTree cu, Tree typeTree, TypeMirror type) {
        if (typeTree != null && start(cu, typeTree) >= 0 && end(cu, typeTree) >= 0) {
            return text(cu, typeTree);
        }
        return type.toString();
    }

    /** Writes a constant's value as Java writes it, cut to 80 characters. */
    private static String constant(Object v) {
        String s;
        if (v instanceof String str) {
            StringBuilder b = new StringBuilder("\"");
            for (char ch : str.toCharArray()) {
                switch (ch) {
                    case '"' -> b.append("\\\"");
                    case '\\' -> b.append("\\\\");
                    case '\n' -> b.append("\\n");
                    case '\t' -> b.append("\\t");
                    case '\r' -> b.append("\\r");
                    default -> b.append(ch);
                }
            }
            s = b.append('"').toString();
        } else if (v instanceof Character ch) {
            s = "'" + (ch == '\'' ? "\\'" : ch.toString()) + "'";
        } else if (v instanceof Long) {
            s = v + "L";
        } else if (v instanceof Float) {
            s = v + "f";
        } else {
            s = v.toString();
        }
        return s.length() > 80 ? s.substring(0, 79) + "…" : s;
    }

    // ---------------------------------------------------------------------
    // Type edges.

    /** Lists the IDs of the map's types that a type names, sorted. */
    List<String> refs(TypeMirror t) {
        Set<String> out = new TreeSet<>();
        collect(t, out, new HashSet<>());
        return new ArrayList<>(out);
    }

    /** Collects the map's types in a type: arguments, arrays, bounds and intersections. */
    private void collect(TypeMirror t, Set<String> out, Set<Element> seen) {
        if (t == null) {
            return;
        }
        switch (t) {
            case ArrayType a -> collect(a.getComponentType(), out, seen);
            case DeclaredType d -> {
                Sym s = byElement.get(d.asElement());
                if (s != null) {
                    out.add(s.id);
                }
                for (TypeMirror arg : d.getTypeArguments()) {
                    collect(arg, out, seen);
                }
            }
            case WildcardType w -> {
                collect(w.getExtendsBound(), out, seen);
                collect(w.getSuperBound(), out, seen);
            }
            case TypeVariable v -> {
                if (seen.add(v.asElement())) {
                    collect(v.getUpperBound(), out, seen);
                    collect(v.getLowerBound(), out, seen);
                }
            }
            case IntersectionType i -> {
                for (TypeMirror b : i.getBounds()) {
                    collect(b, out, seen);
                }
            }
            case UnionType u -> {
                for (TypeMirror b : u.getAlternatives()) {
                    collect(b, out, seen);
                }
            }
            default -> {}
        }
    }

    /** Adds a symbol's type, supertype and override edges. */
    private void typeEdges(Sym s) {
        Element e = s.element;
        if (e instanceof TypeElement te) {
            boolean iface = te.getKind().isInterface();
            Sym sup = byElement.get(c.types.asElement(te.getSuperclass()));
            if (sup != null) {
                edge(s.id, sup.id, "extends", 0);
            }
            for (TypeMirror i : te.getInterfaces()) {
                Sym is = byElement.get(c.types.asElement(i));
                if (is != null) {
                    edge(s.id, is.id, iface ? "extends" : "implements", 0);
                }
            }
        } else if (e instanceof ExecutableElement ex) {
            for (VariableElement p : ex.getParameters()) {
                for (String r : refs(p.asType())) {
                    edge(s.id, r, "param_type", 0);
                }
            }
            if (ex.getKind() == ElementKind.METHOD) {
                for (String r : refs(ex.getReturnType())) {
                    edge(s.id, r, "return_type", 0);
                }
                for (Sym o : overridden(s)) {
                    edge(s.id, o.id, "overrides", 0);
                }
            }
        } else if (e.getKind() == ElementKind.FIELD) {
            for (String r : refs(e.asType())) {
                edge(s.id, r, "field_type", 0);
            }
        }
    }

    /**
     * Finds the methods of the map that a method overrides: the nearest one
     * along each line of supertypes.
     */
    List<Sym> overridden(Sym s) {
        List<Sym> out = new ArrayList<>();
        ExecutableElement m = (ExecutableElement) s.element;
        TypeElement owner = (TypeElement) m.getEnclosingElement();
        if (m.getModifiers().contains(Modifier.STATIC) || m.getModifiers().contains(Modifier.PRIVATE)) {
            return out;
        }
        Deque<TypeMirror> todo = new ArrayDeque<>(c.types.directSupertypes(owner.asType()));
        Set<Element> seen = new HashSet<>();
        while (!todo.isEmpty()) {
            TypeMirror st = todo.poll();
            Element se = c.types.asElement(st);
            if (!(se instanceof TypeElement ste) || !seen.add(ste)) {
                continue;
            }
            Sym found = null;
            for (Element member : ste.getEnclosedElements()) {
                if (member instanceof ExecutableElement x
                        && x.getKind() == ElementKind.METHOD
                        && x.getSimpleName().contentEquals(m.getSimpleName())
                        && c.elements.overrides(m, x, owner)) {
                    found = byElement.get(x);
                    if (found != null) {
                        break;
                    }
                }
            }
            if (found != null) {
                if (!out.contains(found)) {
                    out.add(found);
                }
            } else {
                todo.addAll(c.types.directSupertypes(st));
            }
        }
        return out;
    }

    /** Returns the doc of the first overridden method that has one, or {@code null}. */
    private Map<String, Object> inheritedDoc(Sym s) {
        for (Sym o : overridden(s)) {
            if (o.doc != null) {
                return o.doc;
            }
            Map<String, Object> deeper = inheritedDoc(o);
            if (deeper != null) {
                return deeper;
            }
        }
        return null;
    }

    /**
     * Records one edge; a second use with the same ends and kind raises its
     * count and keeps its first line.
     *
     * @param from the user
     * @param to the thing used
     * @param kind the edge's kind
     * @param line the line of the use, or 0
     */
    void edge(String from, String to, String kind, int line) {
        int[] v = edges.computeIfAbsent(List.of(from, to, kind), k -> new int[] {0, 0});
        if (line > 0 && (v[0] == 0 || line < v[0])) {
            v[0] = line;
        }
        v[1]++;
    }

    /**
     * Records that a test uses a symbol.
     *
     * @param symbolId the symbol's ID
     * @param name the test's name
     * @param location the test's location
     */
    void testUse(String symbolId, String name, Map<String, Object> location) {
        Map<String, Object> use = new LinkedHashMap<>();
        use.put("name", name);
        use.put("location", location);
        tests.computeIfAbsent(symbolId, k -> new TreeMap<>()).put(location.get("path") + "\u0000" + location.get("line") + "\u0000" + name, use);
    }

    // ---------------------------------------------------------------------
    // Source positions.

    /** Returns a tree's first position, or {@link #NOPOS}. */
    long start(CompilationUnitTree cu, Tree t) {
        SourcePositions sp = c.trees.getSourcePositions();
        return sp.getStartPosition(cu, t);
    }

    /** Returns a tree's end position, or {@link #NOPOS} for a tree that javac made. */
    long end(CompilationUnitTree cu, Tree t) {
        return c.trees.getSourcePositions().getEndPosition(cu, t);
    }

    /** Returns the line of a position. */
    static int line(CompilationUnitTree cu, long pos) {
        return pos < 0 ? 1 : (int) cu.getLineMap().getLineNumber(pos);
    }

    /** Returns a file's source text. */
    String source(CompilationUnitTree cu) {
        return sources.computeIfAbsent(cu, k -> {
            try {
                return k.getSourceFile().getCharContent(true).toString();
            } catch (IOException e) {
                return "";
            }
        });
    }

    /** Returns a tree's source text with its white space collapsed. */
    String text(CompilationUnitTree cu, Tree t) {
        long s = start(cu, t);
        long e = end(cu, t);
        if (s < 0 || e < s) {
            return t.toString();
        }
        return collapse(source(cu).substring((int) s, (int) e)).trim();
    }

    /** Collapses each run of white space into one space. */
    static String collapse(String s) {
        return s.replaceAll("\\s+", " ");
    }

    /**
     * Builds a location for a tree.
     *
     * @param f the file
     * @param cu its compilation unit
     * @param t the tree
     * @return {@code {path, line, endLine}}
     */
    Map<String, Object> location(Projects.SourceFile f, CompilationUnitTree cu, Tree t) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("path", req.repoPath(f.abs));
        int l = line(cu, start(cu, t));
        m.put("line", l);
        long e = end(cu, t);
        m.put("endLine", e == NOPOS ? l : line(cu, e));
        return m;
    }

    /** Puts a container's fields back in the schema's order after a late field. */
    private static void reorder(Map<String, Object> m) {
        Map<String, Object> copy = new LinkedHashMap<>(m);
        m.clear();
        for (String k : List.of("id", "kind", "languageKind", "name", "path", "parent", "language", "unit", "doc", "externalImports")) {
            if (copy.containsKey(k)) {
                m.put(k, copy.get(k));
            }
        }
    }

    // ---------------------------------------------------------------------
    // The document.

    /** Writes one symbol in the schema's field order. */
    private Map<String, Object> symbolJson(Sym s) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", s.id);
        m.put("kind", s.kind);
        m.put("languageKind", s.languageKind);
        m.put("name", s.name);
        m.put("parent", s.owner != null ? s.owner.id : "java:file:" + req.repoPath(s.file.abs));
        m.put("language", "java");
        m.put("exported", s.exported);
        Map<String, Object> loc = new LinkedHashMap<>();
        loc.put("path", req.repoPath(s.file.abs));
        loc.put("line", s.line);
        loc.put("endLine", s.endLine);
        m.put("location", loc);
        if (s.doc != null) {
            m.put("doc", s.doc);
        }
        m.putAll(s.extra);
        return m;
    }

    /** Assembles the sorted document and its notes. */
    private Map<String, Object> document(List<Map<String, Object>> entryPoints) {
        for (Map.Entry<String, Set<String>> e : external.entrySet()) {
            Map<String, Object> cont = containers.get(e.getKey());
            if (cont != null && !e.getValue().isEmpty()) {
                cont.put("externalImports", new ArrayList<>(e.getValue()));
            }
        }
        List<Map<String, Object>> edgeList = new ArrayList<>();
        for (Map.Entry<List<String>, int[]> e : edges.entrySet()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("from", e.getKey().get(0));
            m.put("to", e.getKey().get(1));
            m.put("kind", e.getKey().get(2));
            m.put("confidence", "exact");
            if (e.getValue()[0] > 0) {
                m.put("line", e.getValue()[0]);
            }
            if (e.getValue()[1] > 1) {
                m.put("count", e.getValue()[1]);
            }
            edgeList.add(m);
        }
        edgeList.sort(Comparator.comparing((Map<String, Object> m) -> (String) m.get("from"))
                .thenComparing(m -> (String) m.get("kind"))
                .thenComparingInt(m -> (Integer) m.getOrDefault("line", 0))
                .thenComparing(m -> (String) m.get("to")));
        List<Map<String, Object>> symbols = new ArrayList<>();
        for (Sym s : syms) {
            symbols.add(symbolJson(s));
        }
        symbols.sort(Comparator.comparing(m -> (String) m.get("id")));

        Map<String, Object> adapter = new LinkedHashMap<>();
        adapter.put("name", "java");
        adapter.put("version", VERSION);
        adapter.put("language", "java");
        adapter.put("root", req.repoPath(req.root()));
        adapter.put("notes", notes());
        Map<String, Object> tool = new LinkedHashMap<>();
        tool.put("name", NAME);
        tool.put("version", VERSION);
        Map<String, Object> meta = new LinkedHashMap<>();
        meta.put("schemaVersion", 1);
        meta.put("tool", tool);
        meta.put("generated", "");
        meta.put("languages", List.of("java"));
        meta.put("adapters", List.of(adapter));

        Map<String, Object> doc = new LinkedHashMap<>();
        doc.put("version", 1);
        doc.put("meta", meta);
        doc.put("containers", new ArrayList<>(containers.values()));
        doc.put("symbols", symbols);
        doc.put("edges", edgeList);
        if (!entryPoints.isEmpty()) {
            doc.put("entryPoints", entryPoints);
        }
        if (!tests.isEmpty()) {
            Map<String, Object> t = new LinkedHashMap<>();
            for (Map.Entry<String, Map<String, Map<String, Object>>> e : tests.entrySet()) {
                t.put(e.getKey(), new ArrayList<>(e.getValue().values()));
            }
            doc.put("tests", t);
        }
        return doc;
    }

    /** Lists the limits, then what this run met. */
    private List<String> notes() {
        List<String> notes = new ArrayList<>(LIMITS);
        if (c.unresolved > 0) {
            notes.add("javac could not resolve " + c.unresolved + " names; give the project's dependencies with the"
                    + " option classpath or classpathFile to see edges to them.");
        }
        if (!processors.isEmpty()) {
            notes.add("Annotation processors stay off, so the members that these annotations generate do not appear: "
                    + String.join(", ", processors) + ".");
        }
        List<String> split = new ArrayList<>();
        for (Map.Entry<String, Set<String>> e : packageProjects.entrySet()) {
            if (e.getValue().size() > 1) {
                split.add(e.getKey() + " (" + String.join(", ", e.getValue()) + ")");
            }
        }
        if (!split.isEmpty()) {
            notes.add("These packages span two or more projects; each sits under the project of its first file: "
                    + String.join("; ", split) + ".");
        }
        if (!duplicates.isEmpty()) {
            notes.add("A second file declares these classes again; javac keeps the first, and the second stays off"
                    + " the map: " + String.join(", ", duplicates) + ".");
        }
        if (!c.syntaxErrors.isEmpty()) {
            notes.add("These files hold syntax errors, so parts of them may be missing: "
                    + String.join(", ", c.syntaxErrors) + ".");
        }
        if (!projects.moduleInfos.isEmpty()) {
            notes.add("The adapter compiles every file on the class path, so these module declarations stay out: "
                    + String.join(", ", projects.moduleInfos) + ".");
        }
        return notes;
    }

    /** Marks a block of code at a class's top level as an initializer, for {@link Bodies}. */
    static boolean isInitializer(TreePath p) {
        return p.getLeaf() instanceof BlockTree && p.getParentPath() != null && p.getParentPath().getLeaf() instanceof ClassTree;
    }
}
