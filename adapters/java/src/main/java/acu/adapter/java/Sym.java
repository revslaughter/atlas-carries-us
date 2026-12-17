// Holds one symbol of the map while the adapter builds it: the facts for the
// output, and the javac element and tree that they came from.

package acu.adapter.java;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.TreePath;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import javax.lang.model.element.Element;

/** One declaration that the map shows: a type, a member or a constant. */
final class Sym {
    /** The javac element. */
    final Element element;

    /** The declaration's tree path. */
    final TreePath path;

    /** The file that declares it. */
    final Projects.SourceFile file;

    /** The symbol that holds it, or {@code null} for a top-level type. */
    final Sym owner;

    /** The package's qualified name, or {@code (default)}. */
    final String unit;

    /** The neutral kind, such as {@code method}. */
    String kind;

    /** Java's word, such as "record". */
    String languageKind;

    /** The declared name; a constructor holds its type's name. */
    String name;

    /** The path inside the unit, such as {@code Library.find(BookId)}. */
    String pathInUnit;

    /** The ID, set once every symbol's path is known. */
    String id;

    /** Whether code outside the package may use it. */
    boolean exported;

    /** The first line, with annotations and modifiers. */
    int line;

    /** The last line. */
    int endLine;

    /** The doc, or {@code null}. */
    Map<String, Object> doc;

    /** The members, in source order. */
    final List<Sym> members = new ArrayList<>();

    /** Further output fields, in the schema's order: typeParams, signature, type, value, modifiers, annotations, satisfies. */
    final Map<String, Object> extra = new LinkedHashMap<>();

    /**
     * Records a declaration.
     *
     * @param element the javac element
     * @param path the declaration's tree path
     * @param file the file that declares it
     * @param owner the enclosing symbol, or {@code null}
     * @param unit the package's qualified name
     */
    Sym(Element element, TreePath path, Projects.SourceFile file, Sym owner, String unit) {
        this.element = element;
        this.path = path;
        this.file = file;
        this.owner = owner;
        this.unit = unit;
    }

    /** Returns the compilation unit that declares the symbol. */
    CompilationUnitTree cu() {
        return path.getCompilationUnit();
    }
}
