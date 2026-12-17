// Finds the JUnit and TestNG tests in one test file, and records each symbol
// of the map that a test's body names.

package acu.adapter.java;

import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.MemberReferenceTree;
import com.sun.source.tree.MemberSelectTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.NewClassTree;
import com.sun.source.tree.Tree;
import com.sun.source.util.TreePathScanner;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.lang.model.element.Element;
import javax.lang.model.element.Modifier;

/**
 * Records the tests of one file: JUnit 5 and 6 (with {@code @Nested}
 * classes), JUnit 4, and TestNG (a method's or a class's {@code @Test}).
 */
final class TestFinder extends TreePathScanner<Void, Void> {
    /** The annotations that mark a test method. */
    static final Set<String> TEST_METHODS = Set.of(
            "org.junit.jupiter.api.Test",
            "org.junit.jupiter.api.RepeatedTest",
            "org.junit.jupiter.api.TestFactory",
            "org.junit.jupiter.api.TestTemplate",
            "org.junit.jupiter.params.ParameterizedTest",
            "org.junit.Test",
            "org.testng.annotations.Test");

    /** The TestNG annotation that, on a class, makes each public method a test. */
    static final Set<String> TESTNG_CLASS = Set.of("org.testng.annotations.Test");

    /** The extractor that receives the uses. */
    private final Extractor x;

    /** The file. */
    private final Projects.SourceFile file;

    /** The names of the enclosing classes, outermost last. */
    private final Deque<String> classes = new ArrayDeque<>();

    /** For each enclosing class, whether TestNG's class-level {@code @Test} marks it. */
    private final Deque<Boolean> testClasses = new ArrayDeque<>();

    /** The current test's name, or {@code null} outside a test. */
    private String test;

    /** The current test's location. */
    private Map<String, Object> location;

    /** Starts a walk over one test file. */
    TestFinder(Extractor x, Projects.SourceFile file) {
        this.x = x;
        this.file = file;
    }

    /** Walks a named class that sits in the file or in another class; skips local and anonymous ones. */
    @Override
    public Void visitClass(ClassTree ct, Void v) {
        Tree parent = getCurrentPath().getParentPath().getLeaf();
        boolean named = !ct.getSimpleName().isEmpty()
                && (parent instanceof CompilationUnitTree || parent instanceof ClassTree);
        if (!named || test != null) {
            return super.visitClass(ct, v);
        }
        boolean testng = x.ann.find(ct.getModifiers().getAnnotations(), getCurrentPath(), TESTNG_CLASS) != null;
        classes.push(ct.getSimpleName().toString());
        testClasses.push(testng);
        try {
            return super.visitClass(ct, v);
        } finally {
            classes.pop();
            testClasses.pop();
        }
    }

    /** Walks a test method's body with the test as the current one. */
    @Override
    public Void visitMethod(MethodTree mt, Void v) {
        if (test != null || classes.isEmpty() || !(getCurrentPath().getParentPath().getLeaf() instanceof ClassTree)) {
            return super.visitMethod(mt, v);
        }
        boolean annotated = x.ann.find(mt.getModifiers().getAnnotations(), getCurrentPath(), TEST_METHODS) != null;
        Set<Modifier> mods = mt.getModifiers().getFlags();
        boolean byClass = Boolean.TRUE.equals(testClasses.peek())
                && mods.contains(Modifier.PUBLIC)
                && !mods.contains(Modifier.STATIC)
                && !mt.getName().contentEquals("<init>");
        if (!annotated && !byClass) {
            return super.visitMethod(mt, v);
        }
        List<String> names = new ArrayList<>(classes);
        java.util.Collections.reverse(names);
        names.add(mt.getName().toString());
        test = String.join(".", names);
        location = x.location(file, getCurrentPath().getCompilationUnit(), mt);
        try {
            return super.visitMethod(mt, v);
        } finally {
            test = null;
            location = null;
        }
    }

    /** Records a name that resolves to a symbol of the map. */
    @Override
    public Void visitIdentifier(IdentifierTree id, Void v) {
        use(x.c.trees.getElement(getCurrentPath()));
        return super.visitIdentifier(id, v);
    }

    /** Records a qualified name that resolves to a symbol of the map. */
    @Override
    public Void visitMemberSelect(MemberSelectTree ms, Void v) {
        use(x.c.trees.getElement(getCurrentPath()));
        return super.visitMemberSelect(ms, v);
    }

    /** Records a constructor of the map that a {@code new} calls. */
    @Override
    public Void visitNewClass(NewClassTree nc, Void v) {
        use(x.c.trees.getElement(getCurrentPath()));
        return super.visitNewClass(nc, v);
    }

    /** Records a method of the map that a method reference names. */
    @Override
    public Void visitMemberReference(MemberReferenceTree mr, Void v) {
        use(x.c.trees.getElement(getCurrentPath()));
        return super.visitMemberReference(mr, v);
    }

    /** Records the current test against a symbol of the map. */
    private void use(Element e) {
        if (test == null || e == null) {
            return;
        }
        Sym s = x.byElement.get(e);
        if (s != null) {
            x.testUse(s.id, test, location);
        }
    }
}
