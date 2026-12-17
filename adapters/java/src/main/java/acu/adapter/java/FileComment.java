// Finds the comment that describes a whole file: the first comment above the
// package clause, the imports and the first type, apart from a licence
// header and a doc comment that belongs to the first type. It turns that
// comment into a plain doc for the file's container.

package acu.adapter.java;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Reads a file's own comment, as the Go and TypeScript adapters do for their files. */
final class FileComment {
    /** Holds static methods only. */
    private FileComment() {}

    /** The end of a first sentence: a full stop, a question mark or an exclamation mark, then a space or the end. */
    private static final Pattern SENTENCE = Pattern.compile("^(.*?[.!?])(?:\\s|$)", Pattern.DOTALL);

    /**
     * One comment, or a run of line comments with no blank line between them.
     *
     * @param raw the comment as written
     * @param text the comment without its markers
     * @param end the position after the comment
     * @param javadoc whether the comment starts with {@code /**}
     */
    record Group(String raw, String text, int end, boolean javadoc) {}

    /**
     * Returns the text of the comment that describes a file, or {@code null}
     * when the file has none.
     *
     * @param source the file's text
     * @param first the position of the file's first token: the package
     *     clause, the first import or the first type
     * @param typeFirst whether that token starts a type, whose own doc
     *     comment, or a comment right above it, belongs to the type
     * @param packageDoc whether a doc comment right above the first token
     *     documents the package, as in {@code package-info.java}
     * @return the comment's text without its markers
     */
    static String text(String source, int first, boolean typeFirst, boolean packageDoc) {
        List<Group> groups = groups(source, Math.max(0, Math.min(first, source.length())));
        for (int i = 0; i < groups.size(); i++) {
            Group g = groups.get(i);
            if (g.text.isEmpty() || isLicence(g.text)) {
                continue;
            }
            boolean last = i == groups.size() - 1;
            boolean touches = last && !source.substring(g.end, first).matches("(?s).*\\n[ \\t]*\\r?\\n.*");
            if (last && ((g.javadoc && (typeFirst || packageDoc)) || (typeFirst && touches))) {
                return null;
            }
            return g.text;
        }
        return null;
    }

    /**
     * Splits the text before the first token into comments. Line comments
     * on neighbouring lines join into one group.
     *
     * @param s the file's text
     * @param stop the position of the first token
     * @return the groups, in order
     */
    static List<Group> groups(String s, int stop) {
        List<Group> out = new ArrayList<>();
        int i = 0;
        int lastLineEnd = -1;
        while (i < stop) {
            char ch = s.charAt(i);
            if (Character.isWhitespace(ch) || ch == '\uFEFF') {
                i++;
                continue;
            }
            if (s.startsWith("//", i)) {
                int eol = s.indexOf('\n', i);
                int end = eol < 0 || eol > stop ? stop : eol;
                String raw = s.substring(i, end).stripTrailing();
                String line = raw.substring(2);
                line = line.startsWith(" ") ? line.substring(1) : line;
                boolean joins = lastLineEnd >= 0 && !out.isEmpty()
                        && s.substring(lastLineEnd, i).matches("[ \\t]*\\r?\\n[ \\t]*");
                if (joins) {
                    Group prev = out.remove(out.size() - 1);
                    out.add(new Group(prev.raw + "\n" + raw, prev.text + "\n" + line, end, false));
                } else {
                    out.add(new Group(raw, line, end, false));
                }
                lastLineEnd = end;
                i = end;
                continue;
            }
            if (s.startsWith("/*", i)) {
                int close = s.indexOf("*/", i + 2);
                int end = close < 0 ? stop : Math.min(close + 2, stop);
                String raw = s.substring(i, end);
                boolean javadoc = raw.startsWith("/**") && !raw.equals("/**/");
                out.add(new Group(raw, blockText(raw), end, javadoc));
                lastLineEnd = -1;
                i = end;
                continue;
            }
            break;
        }
        List<Group> trimmed = new ArrayList<>();
        for (Group g : out) {
            trimmed.add(new Group(g.raw, g.text.strip(), g.end, g.javadoc));
        }
        return trimmed;
    }

    /** Removes a block comment's markers and the stars at the start of its lines. */
    private static String blockText(String raw) {
        String body = raw.startsWith("/**") ? raw.substring(3) : raw.substring(2);
        if (body.endsWith("*/")) {
            body = body.substring(0, body.length() - 2);
        }
        List<String> lines = new ArrayList<>();
        for (String line : body.split("\\R", -1)) {
            String l = line.strip();
            if (l.startsWith("*")) {
                l = l.substring(1);
                l = l.startsWith(" ") ? l.substring(1) : l;
            }
            lines.add(l.stripTrailing());
        }
        return String.join("\n", lines);
    }

    /** Reports whether a comment holds a licence header, which documents no code. */
    static boolean isLicence(String text) {
        return text.startsWith("Copyright") || text.startsWith("SPDX-License-Identifier")
                || text.contains("Licensed under") || text.contains("license that can be found in the LICENSE file");
    }

    /**
     * Builds a plain doc: one paragraph for each run of lines between blank
     * lines, and the first sentence as the summary.
     *
     * @param text the comment's text
     * @return the doc
     */
    static Map<String, Object> doc(String text) {
        List<Map<String, Object>> description = new ArrayList<>();
        for (String para : text.split("\\n[ \\t]*\\n")) {
            String p = para.replaceAll("\\s+", " ").strip();
            if (!p.isEmpty()) {
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "paragraph");
                b.put("text", Docs.escape(p));
                description.add(b);
            }
        }
        String summary = "";
        if (!description.isEmpty()) {
            String first = text.split("\\n[ \\t]*\\n")[0].replaceAll("\\s+", " ").strip();
            Matcher m = SENTENCE.matcher(first);
            summary = Docs.escape(m.find() ? m.group(1) : first);
        }
        Map<String, Object> doc = new LinkedHashMap<>();
        doc.put("raw", text);
        doc.put("format", "plain");
        doc.put("summary", summary);
        doc.put("description", description);
        return doc;
    }
}
