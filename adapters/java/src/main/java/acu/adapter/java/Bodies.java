// Walks the code of one file that the map shows and records its calls, the
// packages it uses, and the outside packages it imports.

package acu.adapter.java;

import com.sun.source.tree.BlockTree;
import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.ExpressionStatementTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.ImportTree;
import com.sun.source.tree.MemberReferenceTree;
import com.sun.source.tree.MemberSelectTree;
import com.sun.source.tree.MethodInvocationTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.NewClassTree;
import com.sun.source.tree.StatementTree;
import com.sun.source.tree.Tree;
import com.sun.source.tree.VariableTree;
import com.sun.source.util.TreePath;
import com.sun.source.util.TreePathScanner;
import java.util.ArrayList;
import java.util.List;
import java.util.TreeSet;
import javax.lang.model.element.Element;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.ModuleElement;
import javax.lang.model.element.PackageElement;
import javax.lang.model.element.TypeElement;

/**
 * Records the edges that one file's code makes: {@code calls} from each
 * method and constructor, and {@code imports} between packages. It also
 * collects the outside packages that the file imports.
 */
final class Bodies extends TreePathScanner<Void, Void> {
    /** The extractor that receives the edges. */
    private final Extractor x;

    /** The file. */
    private final Projects.SourceFile file;

    /** The members that a call at the current place counts for. */
    private List<String> owners = List.of();

    /** The current file's package container. */
    private String pkgId = "";

    /** Starts a walk over one file. */
    Bodies(Extractor x, Projects.SourceFile file) {
        this.x = x;
        this.file = file;
    }

    /** Notes the file's package and its outside imports, then walks it. */
    @Override
    public Void visitCompilationUnit(CompilationUnitTree cu, Void v) {
        pkgId = Extractor.packageId(Extractor.unitName(cu));
        return super.visitCompilationUnit(cu, v);
    }

    /** Records an import of an outside package; the JDK's and the map's own stay out. */
    @Override
    public Void visitImport(ImportTree imp, Void v) {
        String q = imp.getQualifiedIdentifier().toString();
        TreePath qp = new TreePath(getCurrentPath(), imp.getQualifiedIdentifier());
        String pkg = outsidePackage(q, qp, imp.isStatic());
        if (pkg != null) {
            x.external.computeIfAbsent(pkgId, k -> new TreeSet<>()).add(pkg);
        }
        return super.visitImport(imp, v);
    }

    /**
     * Returns the outside package that an import names, or {@code null} for a
     * package of the map or of the JDK.
     */
    private String outsidePackage(String q, TreePath qp, boolean isStatic) {
        String name = q.endsWith(".*") ? q.substring(0, q.length() - 2) : q;
        TreePath target = q.endsWith(".*") && qp.getLeaf() instanceof MemberSelectTree ms
                ? new TreePath(qp, ms.getExpression())
                : qp;
        Element e = x.c.trees.getElement(target);
        if (isStatic && e != null && !(e instanceof TypeElement) && !(e instanceof PackageElement)) {
            e = e.getEnclosingElement();
        }
        if (e != null && e.asType().getKind() != javax.lang.model.type.TypeKind.ERROR) {
            PackageElement p = x.c.elements.getPackageOf(e);
            if (p == null || x.containers.containsKey(Extractor.packageId(p.getQualifiedName().toString()))) {
                return null;
            }
            ModuleElement m = x.c.elements.getModuleOf(p);
            if (m != null && !m.isUnnamed()) {
                return null;
            }
            return p.getQualifiedName().toString();
        }
        String[] parts = name.split("\\.");
        List<String> out = new ArrayList<>();
        for (String part : parts) {
            if (!part.isEmpty() && Character.isUpperCase(part.charAt(0))) {
                break;
            }
            out.add(part);
        }
        if (out.isEmpty()) {
            return null;
        }
        String pkg = String.join(".", out);
        return x.containers.containsKey(Extractor.packageId(pkg)) ? null : pkg;
    }

    /** Walks a class; a class of the map makes its initializers count for its constructors. */
    @Override
    public Void visitClass(ClassTree ct, Void v) {
        Sym s = x.byElement.get(x.c.trees.getElement(getCurrentPath()));
        if (s == null) {
            return super.visitClass(ct, v);
        }
        List<String> saved = owners;
        owners = List.of();
        try {
            return super.visitClass(ct, v);
        } finally {
            owners = saved;
        }
    }

    /** Walks a method; a method of the map becomes the owner of the calls inside it. */
    @Override
    public Void visitMethod(MethodTree mt, Void v) {
        Element e = x.c.trees.getElement(getCurrentPath());
        Sym s = x.byElement.get(e);
        List<String> saved = owners;
        if (s != null) {
            owners = List.of(s.id);
        } else if (e != null && x.byElement.containsKey(e.getEnclosingElement())) {
            owners = List.of();
        }
        try {
            return super.visitMethod(mt, v);
        } finally {
            owners = saved;
        }
    }

    /** Walks a field; an instance field's initializer counts for its class's constructors. */
    @Override
    public Void visitVariable(VariableTree vt, Void v) {
        Element e = x.c.trees.getElement(getCurrentPath());
        Sym s = x.byElement.get(e);
        if (s == null || s.owner == null) {
            return super.visitVariable(vt, v);
        }
        List<String> saved = owners;
        owners = e.getModifiers().contains(Modifier.STATIC) || e.getKind() == ElementKind.ENUM_CONSTANT
                ? List.of()
                : initOwners(s.owner);
        try {
            return super.visitVariable(vt, v);
        } finally {
            owners = saved;
        }
    }

    /** Walks a block; an instance initializer counts for its class's constructors. */
    @Override
    public Void visitBlock(BlockTree b, Void v) {
        if (!Extractor.isInitializer(getCurrentPath())) {
            return super.visitBlock(b, v);
        }
        Sym owner = x.byElement.get(x.c.trees.getElement(getCurrentPath().getParentPath()));
        List<String> saved = owners;
        owners = b.isStatic() || owner == null ? List.of() : initOwners(owner);
        try {
            return super.visitBlock(b, v);
        } finally {
            owners = saved;
        }
    }

    /**
     * Lists the constructors of a class that run its instance initializers:
     * each one of the map that does not start with {@code this(…)}.
     */
    private List<String> initOwners(Sym type) {
        List<String> out = new ArrayList<>();
        for (Sym m : type.members) {
            if (m.element.getKind() != ElementKind.CONSTRUCTOR) {
                continue;
            }
            MethodTree mt = (MethodTree) m.path.getLeaf();
            if (!startsWithThis(mt)) {
                out.add(m.id);
            }
        }
        return out;
    }

    /** Reports whether a constructor's body starts with a call of {@code this(…)}. */
    private static boolean startsWithThis(MethodTree mt) {
        if (mt.getBody() == null) {
            return false;
        }
        for (StatementTree st : mt.getBody().getStatements()) {
            if (st instanceof ExpressionStatementTree es
                    && es.getExpression() instanceof MethodInvocationTree mi
                    && mi.getMethodSelect() instanceof IdentifierTree id) {
                if (id.getName().contentEquals("this")) {
                    return true;
                }
            }
        }
        return false;
    }

    /** Records a call of a method or constructor of the map. */
    @Override
    public Void visitMethodInvocation(MethodInvocationTree mi, Void v) {
        if (x.end(getCurrentPath().getCompilationUnit(), mi) != Extractor.NOPOS) {
            call(x.c.trees.getElement(getCurrentPath()), nameLine(mi.getMethodSelect()));
        }
        return super.visitMethodInvocation(mi, v);
    }

    /** Records a {@code new} of a class of the map, through its constructor. */
    @Override
    public Void visitNewClass(NewClassTree nc, Void v) {
        call(x.c.trees.getElement(getCurrentPath()), line(nc));
        return super.visitNewClass(nc, v);
    }

    /** Records a method reference to a method or constructor of the map. */
    @Override
    public Void visitMemberReference(MemberReferenceTree mr, Void v) {
        call(x.c.trees.getElement(getCurrentPath()), line(mr));
        return super.visitMemberReference(mr, v);
    }

    /** Records a use of another package's type, written as a simple name. */
    @Override
    public Void visitIdentifier(IdentifierTree id, Void v) {
        used(x.c.trees.getElement(getCurrentPath()));
        return super.visitIdentifier(id, v);
    }

    /** Records a use of another package's type, written as a qualified name. */
    @Override
    public Void visitMemberSelect(MemberSelectTree ms, Void v) {
        used(x.c.trees.getElement(getCurrentPath()));
        return super.visitMemberSelect(ms, v);
    }

    /** Adds an {@code imports} edge when a name resolves to a type of another package. */
    private void used(Element e) {
        if (!(e instanceof TypeElement)) {
            return;
        }
        Sym s = x.byElement.get(e);
        if (s == null) {
            return;
        }
        String to = Extractor.packageId(s.unit.equals("(default)") ? "" : s.unit);
        if (!to.equals(pkgId)) {
            x.edge(pkgId, to, "imports", 0);
        }
    }

    /** Adds a {@code calls} edge from each current owner to a callable of the map. */
    private void call(Element e, int line) {
        if (!(e instanceof ExecutableElement)) {
            return;
        }
        Sym target = x.byElement.get(e);
        if (target == null) {
            return;
        }
        for (String from : owners) {
            x.edge(from, target.id, "calls", line);
        }
    }

    /** Returns the line of a tree's start. */
    private int line(Tree t) {
        CompilationUnitTree cu = getCurrentPath().getCompilationUnit();
        return Extractor.line(cu, x.start(cu, t));
    }

    /** Returns the line of a called method's name, which a chain of calls puts on its own line. */
    private int nameLine(Tree select) {
        CompilationUnitTree cu = getCurrentPath().getCompilationUnit();
        if (select instanceof MemberSelectTree ms) {
            long end = x.end(cu, ms);
            if (end != Extractor.NOPOS) {
                return Extractor.line(cu, end - ms.getIdentifier().length());
            }
        }
        return Extractor.line(cu, x.start(cu, select));
    }
}
