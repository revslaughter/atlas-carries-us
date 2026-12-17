// Tells which outside annotation a written annotation names, also when its
// library sits outside the class path, and reads the strings and names in an
// annotation's arguments.

package acu.adapter.java;

import com.sun.source.tree.AnnotationTree;
import com.sun.source.tree.AssignmentTree;
import com.sun.source.tree.BinaryTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.ExpressionTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.ImportTree;
import com.sun.source.tree.LiteralTree;
import com.sun.source.tree.MemberSelectTree;
import com.sun.source.tree.NewArrayTree;
import com.sun.source.tree.ParenthesizedTree;
import com.sun.source.tree.Tree;
import com.sun.source.util.TreePath;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import javax.lang.model.element.Element;
import javax.lang.model.element.TypeElement;
import javax.lang.model.element.VariableElement;
import javax.lang.model.type.TypeKind;

/**
 * Reads annotations for the test finder and the entry-point plugins. An
 * annotation counts by its resolved type; without its library on the class
 * path, by a single-type import, an on-demand import of its package, or a
 * qualified name as written.
 */
final class Annotations {
    /** The compiler run whose trees and elements answer. */
    private final Compile c;

    /** Starts a reader over one compiler run. */
    Annotations(Compile c) {
        this.c = c;
    }

    /**
     * Lists the qualified names that an annotation may stand for.
     *
     * @param ann the annotation
     * @param annPath the annotation's path
     * @return one name when javac resolved it or the code wrote it in full;
     *     else one name per import that fits
     */
    Set<String> names(AnnotationTree ann, TreePath annPath) {
        Set<String> out = new LinkedHashSet<>();
        Tree type = ann.getAnnotationType();
        Element e = c.trees.getElement(new TreePath(annPath, type));
        if (e instanceof TypeElement te && te.asType().getKind() != TypeKind.ERROR) {
            out.add(te.getQualifiedName().toString());
            return out;
        }
        String written = type.toString();
        if (written.contains(".")) {
            out.add(written);
            return out;
        }
        CompilationUnitTree cu = annPath.getCompilationUnit();
        for (ImportTree imp : cu.getImports()) {
            if (imp.isStatic()) {
                continue;
            }
            String q = imp.getQualifiedIdentifier().toString();
            if (q.endsWith("." + written)) {
                out.clear();
                out.add(q);
                return out;
            }
            if (q.endsWith(".*")) {
                out.add(q.substring(0, q.length() - 1) + written);
            }
        }
        return out;
    }

    /**
     * Reports whether an annotation stands for one of the given types.
     *
     * @param ann the annotation
     * @param annPath the annotation's path
     * @param wanted qualified names
     * @return {@code true} when one name fits
     */
    boolean is(AnnotationTree ann, TreePath annPath, Set<String> wanted) {
        for (String n : names(ann, annPath)) {
            if (wanted.contains(n)) {
                return true;
            }
        }
        return false;
    }

    /**
     * Returns the first annotation in a list that stands for one of the given
     * types, or {@code null}.
     *
     * @param anns the annotations of a declaration
     * @param declPath the declaration's path
     * @param wanted qualified names
     * @return the annotation's path, or {@code null}
     */
    TreePath find(List<? extends AnnotationTree> anns, TreePath declPath, Set<String> wanted) {
        for (AnnotationTree a : anns) {
            TreePath p = TreePath.getPath(declPath, a);
            if (p != null && is(a, p, wanted)) {
                return p;
            }
        }
        return null;
    }

    /**
     * Returns the expression of one argument of an annotation, or
     * {@code null}. A lone argument counts as {@code value}.
     *
     * @param annPath the annotation's path
     * @param name the element's name, such as {@code path}
     * @return the argument's path
     */
    static TreePath argument(TreePath annPath, String name) {
        AnnotationTree ann = (AnnotationTree) annPath.getLeaf();
        for (ExpressionTree arg : ann.getArguments()) {
            if (arg instanceof AssignmentTree a) {
                if (a.getVariable() instanceof IdentifierTree id && id.getName().contentEquals(name)) {
                    return new TreePath(new TreePath(annPath, a), a.getExpression());
                }
            } else if (name.equals("value")) {
                return new TreePath(annPath, arg);
            }
        }
        return null;
    }

    /**
     * Folds an expression of string constants into its strings: a literal,
     * a constant, {@code +}, or an array of those.
     *
     * @param p the expression's path, or {@code null}
     * @return the strings, or {@code null} when one part has no known value
     */
    List<String> strings(TreePath p) {
        List<String> out = new ArrayList<>();
        if (p == null) {
            return out;
        }
        if (p.getLeaf() instanceof NewArrayTree arr) {
            for (ExpressionTree e : arr.getInitializers()) {
                String s = string(new TreePath(p, e));
                if (s == null) {
                    return null;
                }
                out.add(s);
            }
            return out;
        }
        String s = string(p);
        if (s == null) {
            return null;
        }
        out.add(s);
        return out;
    }

    /** Folds one expression into a string, or returns {@code null}. */
    private String string(TreePath p) {
        Tree t = p.getLeaf();
        if (t instanceof LiteralTree lit) {
            return lit.getValue() == null ? null : lit.getValue().toString();
        }
        if (t instanceof ParenthesizedTree par) {
            return string(new TreePath(p, par.getExpression()));
        }
        if (t instanceof BinaryTree b && b.getKind() == Tree.Kind.PLUS) {
            String l = string(new TreePath(p, b.getLeftOperand()));
            String r = string(new TreePath(p, b.getRightOperand()));
            return l == null || r == null ? null : l + r;
        }
        if (t instanceof IdentifierTree || t instanceof MemberSelectTree) {
            Element e = c.trees.getElement(p);
            if (e instanceof VariableElement v && v.getConstantValue() != null) {
                return v.getConstantValue().toString();
            }
        }
        return null;
    }

    /**
     * Reads the simple names in an argument, such as {@code GET} in
     * {@code method = RequestMethod.GET} or in an array of such names.
     *
     * @param p the expression's path, or {@code null}
     * @return the names, in order
     */
    static List<String> names(TreePath p) {
        List<String> out = new ArrayList<>();
        if (p == null) {
            return out;
        }
        List<Tree> parts = new ArrayList<>();
        if (p.getLeaf() instanceof NewArrayTree arr) {
            parts.addAll(arr.getInitializers());
        } else {
            parts.add(p.getLeaf());
        }
        for (Tree t : parts) {
            if (t instanceof MemberSelectTree ms) {
                out.add(ms.getIdentifier().toString());
            } else if (t instanceof IdentifierTree id) {
                out.add(id.getName().toString());
            }
        }
        return out;
    }
}
