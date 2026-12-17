// Turns Javadoc, in its HTML form (/** */) and its Markdown form (///), into
// the data format's doc: blocks, the inline subset, block tags, and links
// that javac resolves.

package acu.adapter.java;

import com.sun.source.doctree.AttributeTree;
import com.sun.source.doctree.BlockTagTree;
import com.sun.source.doctree.DeprecatedTree;
import com.sun.source.doctree.DocCommentTree;
import com.sun.source.doctree.DocTree;
import com.sun.source.doctree.EndElementTree;
import com.sun.source.doctree.EntityTree;
import com.sun.source.doctree.IndexTree;
import com.sun.source.doctree.InlineTagTree;
import com.sun.source.doctree.LinkTree;
import com.sun.source.doctree.LiteralTree;
import com.sun.source.doctree.ParamTree;
import com.sun.source.doctree.RawTextTree;
import com.sun.source.doctree.ReferenceTree;
import com.sun.source.doctree.ReturnTree;
import com.sun.source.doctree.SeeTree;
import com.sun.source.doctree.SinceTree;
import com.sun.source.doctree.SnippetTree;
import com.sun.source.doctree.StartElementTree;
import com.sun.source.doctree.SummaryTree;
import com.sun.source.doctree.SystemPropertyTree;
import com.sun.source.doctree.TextTree;
import com.sun.source.doctree.ThrowsTree;
import com.sun.source.doctree.UnknownBlockTagTree;
import com.sun.source.doctree.UnknownInlineTagTree;
import com.sun.source.doctree.ValueTree;
import com.sun.source.util.DocTreePath;
import com.sun.source.util.TreePath;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import javax.lang.model.element.Element;
import javax.lang.model.element.PackageElement;
import javax.lang.model.element.VariableElement;
import javax.lang.model.util.Elements;

/** Converts doc comments. */
final class Docs {
    /** The extractor whose symbols links point at. */
    private final Extractor x;

    /** Starts a converter over one extractor. */
    Docs(Extractor x) {
        this.x = x;
    }

    /**
     * Escapes the characters that the inline subset reads as markup.
     *
     * @param s plain text
     * @return the text with {@code \}, {@code `}, {@code *}, {@code [} and
     *     {@code ]} escaped
     */
    static String escape(String s) {
        StringBuilder b = new StringBuilder(s.length());
        for (char c : s.toCharArray()) {
            if ("\\`*[]".indexOf(c) >= 0) {
                b.append('\\');
            }
            b.append(c);
        }
        return b.toString();
    }

    /**
     * Builds the doc of a declaration, or returns {@code null} when it has no
     * doc comment.
     *
     * @param path the declaration's path
     * @param e its element
     * @return the doc
     */
    Map<String, Object> of(TreePath path, Element e) {
        DocCommentTree dc = x.c.trees.getDocCommentTree(path);
        String raw = x.c.elements.getDocComment(e);
        if (dc == null || raw == null) {
            return null;
        }
        boolean md = x.c.elements.getDocCommentKind(e) == Elements.DocCommentKind.END_OF_LINE;
        Comment c = new Comment(new DocTreePath(path, dc), md);
        Map<String, Object> doc = new LinkedHashMap<>();
        doc.put("raw", rawText(raw));
        doc.put("format", "javadoc");
        String summary = null;
        for (DocTree t : dc.getFullBody()) {
            if (t instanceof SummaryTree st) {
                summary = c.inline(st.getSummary());
            }
        }
        List<Map<String, Object>> description = c.blocks(dc.getFullBody());
        if (summary == null) {
            summary = c.inline(dc.getFirstSentence());
        }
        if (summary.isEmpty() && !description.isEmpty() && description.get(0).get("text") instanceof String t) {
            summary = t;
        }
        doc.put("summary", summary);
        doc.put("description", description);
        Map<String, Object> params = new LinkedHashMap<>();
        Map<String, Object> typeParams = new LinkedHashMap<>();
        List<Object> throwsList = new ArrayList<>();
        List<Object> see = new ArrayList<>();
        List<Object> tags = new ArrayList<>();
        String returns = c.inlineReturn;
        String deprecated = null;
        String since = null;
        for (DocTree t : dc.getBlockTags()) {
            switch (t) {
                case ParamTree p -> (p.isTypeParameter() ? typeParams : params)
                        .put(p.getName().getName().toString(), c.inline(p.getDescription()));
                case ReturnTree r -> returns = c.inline(r.getDescription());
                case ThrowsTree th -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("type", display(th.getExceptionName().getSignature()));
                    m.put("text", c.inline(th.getDescription()));
                    throwsList.add(m);
                }
                case SeeTree s -> see.add(c.see(s));
                case SinceTree s -> since = Extractor.collapse(text(s.getBody())).trim();
                case DeprecatedTree d -> deprecated = c.inline(d.getBody());
                case UnknownBlockTagTree u -> tags.add(tag(u.getTagName(), c.inline(u.getContent())));
                case BlockTagTree b -> tags.add(tag(b.getTagName(), c.inline(blockContent(b))));
                default -> {}
            }
        }
        if (deprecated == null && x.c.elements.isDeprecated(e)) {
            deprecated = "";
        }
        if (!params.isEmpty()) {
            doc.put("params", params);
        }
        if (!typeParams.isEmpty()) {
            doc.put("typeParams", typeParams);
        }
        if (returns != null) {
            doc.put("returns", returns);
        }
        if (!throwsList.isEmpty()) {
            doc.put("throws", throwsList);
        }
        if (!see.isEmpty()) {
            doc.put("seeAlso", see);
        }
        if (deprecated != null) {
            doc.put("deprecated", deprecated);
        }
        if (since != null) {
            doc.put("since", since);
        }
        if (!tags.isEmpty()) {
            doc.put("tags", tags);
        }
        return doc;
    }

    /** Builds one other tag. */
    private static Map<String, Object> tag(String name, String text) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("name", name);
        m.put("text", text);
        return m;
    }

    /** Returns the text parts of a block tag that has no case of its own, such as {@code @author}. */
    private static List<? extends DocTree> blockContent(BlockTagTree b) {
        return switch (b) {
            case com.sun.source.doctree.AuthorTree a -> a.getName();
            case com.sun.source.doctree.VersionTree v -> v.getBody();
            case com.sun.source.doctree.SerialTree s -> s.getDescription();
            case com.sun.source.doctree.SerialDataTree s -> s.getDescription();
            case com.sun.source.doctree.HiddenTree h -> h.getBody();
            case com.sun.source.doctree.ProvidesTree p -> p.getDescription();
            case com.sun.source.doctree.UsesTree u -> u.getDescription();
            default -> List.of();
        };
    }

    /** Returns the plain text of doc nodes, as written. */
    private static String text(List<? extends DocTree> nodes) {
        StringBuilder b = new StringBuilder();
        for (DocTree t : nodes) {
            b.append(t);
        }
        return b.toString();
    }

    /** Cleans the raw comment: no blank lines at the ends, no shared one-space indent. */
    private static String rawText(String raw) {
        List<String> lines = new ArrayList<>(List.of(raw.split("\n", -1)));
        while (!lines.isEmpty() && lines.get(0).isBlank()) {
            lines.remove(0);
        }
        while (!lines.isEmpty() && lines.get(lines.size() - 1).isBlank()) {
            lines.remove(lines.size() - 1);
        }
        boolean shared = lines.stream().allMatch(l -> l.isBlank() || l.startsWith(" "));
        List<String> out = new ArrayList<>();
        for (String l : lines) {
            String s = shared && l.startsWith(" ") ? l.substring(1) : l;
            out.add(s.stripTrailing());
        }
        return String.join("\n", out);
    }

    /** Writes a reference's signature for a reader: {@code Book#title()} becomes {@code Book.title()}. */
    static String display(String signature) {
        String s = signature.startsWith("#") ? signature.substring(1) : signature;
        return s.replace('#', '.');
    }

    /** Returns the ID of a symbol or package of the map, or {@code null}. */
    private String idOf(Element e) {
        if (e == null) {
            return null;
        }
        Sym s = x.byElement.get(e);
        if (s != null) {
            return s.id;
        }
        if (e instanceof PackageElement p) {
            String id = Extractor.packageId(p.getQualifiedName().toString());
            return x.containers.containsKey(id) ? id : null;
        }
        return null;
    }

    /** One comment being converted: its path, its form, and what its body says about the result. */
    private final class Comment {
        /** The comment's path, for resolving references. */
        private final DocTreePath base;

        /** Whether the comment takes the Markdown form. */
        private final boolean markdown;

        /** The text of an inline {@code {@return}}, or {@code null}. */
        String inlineReturn;

        /** Starts a conversion. */
        Comment(DocTreePath base, boolean markdown) {
            this.base = base;
            this.markdown = markdown;
        }

        /** Converts body nodes into blocks. */
        List<Map<String, Object>> blocks(List<? extends DocTree> nodes) {
            return markdown ? markdownBlocks(nodes) : new Html(this).run(nodes);
        }

        /** Converts nodes into one line of inline text. */
        String inline(List<? extends DocTree> nodes) {
            if (markdown) {
                List<DocTree> holes = new ArrayList<>();
                return Markdown.inline(withHoles(nodes, holes), i -> render(holes.get(i)));
            }
            StringBuilder b = new StringBuilder();
            for (Map<String, Object> block : new Html(this).run(nodes)) {
                Object t = block.get("text");
                if (t == null && block.get("items") instanceof List<?> items) {
                    t = String.join(" ", items.stream().map(Object::toString).toList());
                }
                if (t == null && block.get("code") instanceof String code) {
                    t = "`" + Extractor.collapse(code).trim() + "`";
                }
                if (t != null) {
                    b.append(b.isEmpty() ? "" : " ").append(t);
                }
            }
            return b.toString().trim();
        }

        /** Converts a Markdown body, with Javadoc's tags as holes and snippets as code blocks. */
        private List<Map<String, Object>> markdownBlocks(List<? extends DocTree> nodes) {
            List<Map<String, Object>> out = new ArrayList<>();
            List<DocTree> run = new ArrayList<>();
            for (DocTree t : nodes) {
                if (t instanceof SnippetTree sn) {
                    out.addAll(markdownRun(run));
                    run.clear();
                    out.add(snippet(sn));
                } else {
                    run.add(t);
                }
            }
            out.addAll(markdownRun(run));
            return out;
        }

        /** Converts a run of Markdown text and inline tags. */
        private List<Map<String, Object>> markdownRun(List<DocTree> run) {
            List<DocTree> holes = new ArrayList<>();
            return Markdown.blocks(withHoles(run, holes), i -> render(holes.get(i)));
        }

        /** Joins Markdown text, with a numbered hole for each other node. */
        private String withHoles(List<? extends DocTree> nodes, List<DocTree> holes) {
            StringBuilder b = new StringBuilder();
            for (DocTree t : nodes) {
                if (t instanceof RawTextTree r && t.getKind() == DocTree.Kind.MARKDOWN) {
                    b.append(r.getContent());
                } else if (t instanceof TextTree tt) {
                    b.append(tt.getBody());
                } else {
                    b.append(Markdown.OPEN).append(holes.size()).append(Markdown.CLOSE);
                    holes.add(t);
                }
            }
            return b.toString();
        }

        /** Renders one inline tag as inline text. */
        String render(DocTree t) {
            return switch (t) {
                case LinkTree l -> link(l);
                case LiteralTree lit -> t.getKind() == DocTree.Kind.CODE
                        ? "`" + lit.getBody().getBody().replace('`', '\'') + "`"
                        : escape(lit.getBody().getBody());
                case ValueTree v -> value(v);
                case ReturnTree r -> {
                    inlineReturn = inline(r.getDescription());
                    yield "Returns " + inlineReturn;
                }
                case SummaryTree s -> inline(s.getSummary());
                case IndexTree ix -> inline(List.of(ix.getSearchTerm()));
                case SystemPropertyTree sp -> "`" + sp.getPropertyName() + "`";
                case SnippetTree sn -> "`" + (sn.getBody() == null ? "" : Extractor.collapse(sn.getBody().getBody()).trim()) + "`";
                case UnknownInlineTagTree u -> inline(u.getContent());
                case EntityTree en -> escape(entity(en.getName().toString()));
                case TextTree tt -> escape(tt.getBody());
                case InlineTagTree it -> it.getKind() == DocTree.Kind.INHERIT_DOC || it.getKind() == DocTree.Kind.DOC_ROOT
                        ? ""
                        : escape(t.toString());
                default -> escape(t.toString());
            };
        }

        /** Renders {@code {@link}}, {@code {@linkplain}} or a Markdown reference link. */
        private String link(LinkTree l) {
            ReferenceTree ref = l.getReference();
            String label = l.getLabel().isEmpty() ? escape(display(ref.getSignature())) : inline(l.getLabel());
            String id = idOf(x.c.trees.getElement(new DocTreePath(new DocTreePath(base, l), ref)));
            if (id != null) {
                return "[" + label + "](sym:" + id + ")";
            }
            return l.getLabel().isEmpty() ? "`" + display(ref.getSignature()) + "`" : label;
        }

        /**
         * Renders an {@code @see} tag: a reference, linked when it resolves
         * and labelled by the text after it; or a quoted text or an HTML link.
         */
        String see(SeeTree s) {
            List<? extends DocTree> parts = s.getReference();
            if (!parts.isEmpty() && parts.get(0) instanceof ReferenceTree ref) {
                List<? extends DocTree> rest = parts.subList(1, parts.size());
                String shown = rest.isEmpty() ? escape(display(ref.getSignature())) : inline(rest);
                String id = idOf(x.c.trees.getElement(new DocTreePath(new DocTreePath(base, s), ref)));
                return id != null ? "[" + shown + "](sym:" + id + ")" : rest.isEmpty() ? "`" + display(ref.getSignature()) + "`" : shown;
            }
            String text = inline(parts);
            return text.length() > 1 && text.startsWith("\"") && text.endsWith("\"") ? text.substring(1, text.length() - 1) : text;
        }

        /** Renders {@code {@value}}: the constant's value as code. */
        private String value(ValueTree v) {
            ReferenceTree ref = v.getReference();
            if (ref == null) {
                return "";
            }
            Element e = x.c.trees.getElement(new DocTreePath(new DocTreePath(base, v), ref));
            if (e instanceof VariableElement ve && ve.getConstantValue() != null) {
                Object cv = ve.getConstantValue();
                return "`" + (cv instanceof String s ? "\"" + s + "\"" : cv.toString()) + "`";
            }
            return "`" + display(ref.getSignature()) + "`";
        }

        /** Builds a code block from a snippet. */
        Map<String, Object> snippet(SnippetTree sn) {
            String lang = "java";
            for (DocTree a : sn.getAttributes()) {
                if (a instanceof AttributeTree at && at.getName().contentEquals("lang") && !at.getValue().isEmpty()) {
                    lang = text(at.getValue());
                }
            }
            return Markdown.code(Markdown.dedent(sn.getBody() == null ? "" : sn.getBody().getBody()), lang);
        }
    }

    /** Decodes an HTML entity by its name or number. */
    static String entity(String name) {
        if (name.startsWith("#x") || name.startsWith("#X")) {
            return new String(Character.toChars(Integer.parseInt(name.substring(2), 16)));
        }
        if (name.startsWith("#")) {
            return new String(Character.toChars(Integer.parseInt(name.substring(1))));
        }
        return switch (name) {
            case "lt" -> "<";
            case "gt" -> ">";
            case "amp" -> "&";
            case "quot" -> "\"";
            case "apos" -> "'";
            case "nbsp" -> " ";
            case "mdash" -> "—";
            case "ndash" -> "–";
            case "hellip" -> "…";
            case "copy" -> "©";
            default -> "&" + name + ";";
        };
    }

    /** Builds blocks from an HTML Javadoc body, node by node. */
    private final class Html {
        /** The comment, for links and tags. */
        private final Comment c;

        /** The finished blocks. */
        private final List<Map<String, Object>> out = new ArrayList<>();

        /** The paragraph being written. */
        private final StringBuilder para = new StringBuilder();

        /** The open list's items, or {@code null}. */
        private List<String> items;

        /** Whether the open list counts its items. */
        private boolean ordered;

        /** The list item being written, or {@code null}. */
        private StringBuilder item;

        /** The code of an open {@code <pre>}, or {@code null}. */
        private StringBuilder pre;

        /** The level of an open heading, or 0. */
        private int heading;

        /** The text of an open heading. */
        private final StringBuilder head = new StringBuilder();

        /** The text of an open quote, or {@code null}. */
        private StringBuilder quote;

        /** The text of an open {@code <code>}, or {@code null}. */
        private StringBuilder code;

        /** The address of an open link, or {@code null}. */
        private String href;

        /** The label of an open link. */
        private StringBuilder label;

        /** Starts a builder. */
        Html(Comment c) {
            this.c = c;
        }

        /** Converts the nodes and returns the blocks. */
        List<Map<String, Object>> run(List<? extends DocTree> nodes) {
            for (DocTree t : nodes) {
                node(t);
            }
            if (pre != null) {
                endPre();
            }
            endList();
            if (heading > 0) {
                endHeading();
            }
            if (quote != null) {
                endQuote();
            }
            flush();
            return out;
        }

        /** Returns the text that inline output goes to now. */
        private StringBuilder sink() {
            if (label != null) {
                return label;
            }
            if (heading > 0) {
                return head;
            }
            if (item != null) {
                return item;
            }
            if (quote != null) {
                return quote;
            }
            return para;
        }

        /** Handles one node. */
        private void node(DocTree t) {
            switch (t) {
                case TextTree tt -> text(tt.getBody());
                case EntityTree en -> text(entity(en.getName().toString()));
                case StartElementTree se -> start(se);
                case EndElementTree ee -> end(ee.getName().toString().toLowerCase(Locale.ROOT));
                case SnippetTree sn -> {
                    flush();
                    out.add(c.snippet(sn));
                }
                case LiteralTree lit when pre != null -> pre.append(lit.getBody().getBody());
                case LiteralTree lit when code != null -> code.append(lit.getBody().getBody());
                default -> {
                    String r = c.render(t);
                    if (pre != null) {
                        pre.append(t instanceof LinkTree l ? display(l.getReference().getSignature()) : t.toString());
                    } else if (code != null) {
                        code.append(r.replace("`", ""));
                    } else {
                        sink().append(r);
                    }
                }
            }
        }

        /** Handles running text: kept as written in code, else escaped, with blank lines splitting paragraphs. */
        private void text(String s) {
            if (pre != null) {
                pre.append(s);
                return;
            }
            if (code != null) {
                code.append(s);
                return;
            }
            String[] parts = s.split("\\n[ \\t]*\\n", -1);
            for (int i = 0; i < parts.length; i++) {
                if (i > 0 && sink() == para) {
                    flush();
                }
                sink().append(escape(parts[i].replaceAll("\\s+", " ")));
            }
        }

        /** Handles an HTML start tag. */
        private void start(StartElementTree se) {
            String name = se.getName().toString().toLowerCase(Locale.ROOT);
            switch (name) {
                case "p" -> {
                    if (item == null && quote == null) {
                        flush();
                    }
                }
                case "br" -> sink().append(pre != null ? "\n" : " ");
                case "pre" -> {
                    flush();
                    pre = new StringBuilder();
                }
                case "ul", "ol" -> {
                    flush();
                    endList();
                    items = new ArrayList<>();
                    ordered = name.equals("ol");
                }
                case "li" -> {
                    endItem();
                    item = new StringBuilder();
                }
                case "h1", "h2", "h3", "h4", "h5", "h6" -> {
                    flush();
                    heading = name.charAt(1) - '0';
                    head.setLength(0);
                }
                case "blockquote" -> {
                    flush();
                    quote = new StringBuilder();
                }
                case "b", "strong" -> {
                    if (code == null && pre == null) {
                        sink().append("**");
                    }
                }
                case "i", "em", "cite" -> {
                    if (code == null && pre == null) {
                        sink().append('*');
                    }
                }
                case "code", "tt", "kbd", "samp", "var" -> {
                    if (pre == null && code == null) {
                        code = new StringBuilder();
                    }
                }
                case "a" -> {
                    for (DocTree a : se.getAttributes()) {
                        if (a instanceof AttributeTree at && at.getName().contentEquals("href")) {
                            href = Docs.text(at.getValue());
                        }
                    }
                    if (pre == null && code == null) {
                        label = new StringBuilder();
                    }
                }
                default -> {}
            }
        }

        /** Handles an HTML end tag. */
        private void end(String name) {
            switch (name) {
                case "p" -> {
                    if (item == null && quote == null) {
                        flush();
                    }
                }
                case "pre" -> endPre();
                case "ul", "ol" -> endList();
                case "li" -> endItem();
                case "h1", "h2", "h3", "h4", "h5", "h6" -> endHeading();
                case "blockquote" -> endQuote();
                case "b", "strong" -> {
                    if (code == null && pre == null) {
                        sink().append("**");
                    }
                }
                case "i", "em", "cite" -> {
                    if (code == null && pre == null) {
                        sink().append('*');
                    }
                }
                case "code", "tt", "kbd", "samp", "var" -> {
                    if (code != null) {
                        String s = code.toString().replaceAll("\\s+", " ").trim().replace('`', '\'');
                        code = null;
                        if (!s.isEmpty()) {
                            sink().append('`').append(s).append('`');
                        }
                    }
                }
                case "a" -> {
                    if (label != null) {
                        String l = label.toString().trim();
                        label = null;
                        if (href != null && href.matches("^(https?|mailto):.*")) {
                            sink().append('[').append(l).append("](").append(href).append(')');
                        } else {
                            sink().append(l);
                        }
                    }
                    href = null;
                }
                default -> {}
            }
        }

        /** Ends an open {@code <pre>} as a code block. */
        private void endPre() {
            if (pre == null) {
                return;
            }
            String s = Markdown.dedent(pre.toString());
            pre = null;
            if (!s.isEmpty()) {
                out.add(Markdown.code(s, "java"));
            }
        }

        /** Ends the open list item. */
        private void endItem() {
            if (item != null && items != null) {
                String s = item.toString().replaceAll("\\s+", " ").trim();
                if (!s.isEmpty()) {
                    items.add(s);
                }
            }
            item = null;
        }

        /** Ends the open list as a block. */
        private void endList() {
            endItem();
            if (items != null && !items.isEmpty()) {
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "list");
                b.put("ordered", ordered);
                b.put("items", items);
                out.add(b);
            }
            items = null;
        }

        /** Ends the open heading as a block. */
        private void endHeading() {
            if (heading == 0) {
                return;
            }
            String s = head.toString().replaceAll("\\s+", " ").trim();
            if (!s.isEmpty()) {
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "heading");
                b.put("level", heading);
                b.put("text", s);
                out.add(b);
            }
            heading = 0;
        }

        /** Ends the open quote as a block. */
        private void endQuote() {
            if (quote == null) {
                return;
            }
            String s = quote.toString().replaceAll("\\s+", " ").trim();
            quote = null;
            if (!s.isEmpty()) {
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "quote");
                b.put("text", s);
                out.add(b);
            }
        }

        /** Ends the open paragraph as a block. */
        private void flush() {
            String s = para.toString().replaceAll("\\s+", " ").trim();
            para.setLength(0);
            if (!s.isEmpty()) {
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "paragraph");
                b.put("text", s);
                out.add(b);
            }
        }
    }
}
