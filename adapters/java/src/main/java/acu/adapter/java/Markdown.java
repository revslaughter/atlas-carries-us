// Turns the Markdown body of a /// doc comment into the data format's blocks
// and inline subset. Javadoc's own tags reach it as numbered holes, which the
// caller fills.

package acu.adapter.java;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.IntFunction;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Converts Markdown to blocks: paragraphs, lists, fenced and indented code,
 * headings and quotes; and inline: code spans, emphasis, strong text and web
 * links. A hole, {@link #OPEN} + number + {@link #CLOSE}, stands for a
 * Javadoc tag that the caller renders.
 */
final class Markdown {
    /** Opens a hole. */
    static final char OPEN = '';

    /** Closes a hole. */
    static final char CLOSE = '';

    /** A code fence and its info string. */
    private static final Pattern FENCE = Pattern.compile("^\\s{0,3}(`{3,}|~{3,})\\s*([^`\\s]*).*$");

    /** An ATX heading. */
    private static final Pattern HEADING = Pattern.compile("^\\s{0,3}(#{1,6})\\s+(.*?)\\s*#*\\s*$");

    /** A quote line. */
    private static final Pattern QUOTE = Pattern.compile("^\\s{0,3}>\\s?(.*)$");

    /** A list item, bulleted or numbered. */
    private static final Pattern ITEM = Pattern.compile("^\\s{0,3}([-*+]|\\d{1,9}[.)])\\s+(.*)$");

    /** A thematic break. */
    private static final Pattern BREAK = Pattern.compile("^\\s{0,3}([-*_])(\\s*\\1){2,}\\s*$");

    /** An autolink, such as {@code <https://example.com>}. */
    private static final Pattern AUTOLINK = Pattern.compile("^<((?:https?|mailto):[^\\s<>]+)>");

    /** Holds static methods only. */
    private Markdown() {}

    /**
     * Converts a Markdown text into blocks.
     *
     * @param text the text, with holes
     * @param holes renders hole number {@code i} as inline text
     * @return the blocks
     */
    static List<Map<String, Object>> blocks(String text, IntFunction<String> holes) {
        List<Map<String, Object>> out = new ArrayList<>();
        String[] lines = text.split("\n", -1);
        List<String> para = new ArrayList<>();
        int i = 0;
        while (i < lines.length) {
            String line = lines[i];
            Matcher m;
            if ((m = FENCE.matcher(line)).matches()) {
                paragraph(out, para, holes);
                String fence = m.group(1);
                String lang = m.group(2);
                StringBuilder code = new StringBuilder();
                i++;
                while (i < lines.length && !lines[i].trim().startsWith(fence)) {
                    code.append(lines[i]).append('\n');
                    i++;
                }
                i++;
                out.add(code(dedent(code.toString()), lang.isEmpty() ? "java" : lang));
            } else if (line.isBlank() || BREAK.matcher(line).matches()) {
                paragraph(out, para, holes);
                i++;
            } else if ((m = HEADING.matcher(line)).matches()) {
                paragraph(out, para, holes);
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "heading");
                b.put("level", m.group(1).length());
                b.put("text", inline(m.group(2), holes));
                out.add(b);
                i++;
            } else if (QUOTE.matcher(line).matches()) {
                paragraph(out, para, holes);
                List<String> q = new ArrayList<>();
                while (i < lines.length && (m = QUOTE.matcher(lines[i])).matches()) {
                    q.add(m.group(1));
                    i++;
                }
                Map<String, Object> b = new LinkedHashMap<>();
                b.put("type", "quote");
                b.put("text", inline(String.join(" ", q), holes));
                out.add(b);
            } else if ((m = ITEM.matcher(line)).matches()) {
                paragraph(out, para, holes);
                i = list(lines, i, out, holes);
            } else if (para.isEmpty() && (line.startsWith("    ") || line.startsWith("\t"))) {
                StringBuilder code = new StringBuilder();
                while (i < lines.length && (lines[i].isBlank() || lines[i].startsWith("    ") || lines[i].startsWith("\t"))) {
                    code.append(lines[i]).append('\n');
                    i++;
                }
                out.add(code(dedent(code.toString()), "java"));
            } else {
                para.add(line.trim());
                i++;
            }
        }
        paragraph(out, para, holes);
        return out;
    }

    /** Reads one list from its first item and adds it; returns the next line. */
    private static int list(String[] lines, int i, List<Map<String, Object>> out, IntFunction<String> holes) {
        Matcher first = ITEM.matcher(lines[i]);
        first.matches();
        boolean ordered = Character.isDigit(first.group(1).charAt(0));
        List<String> items = new ArrayList<>();
        StringBuilder item = null;
        while (i < lines.length) {
            String line = lines[i];
            Matcher m = ITEM.matcher(line);
            if (m.matches() && Character.isDigit(m.group(1).charAt(0)) == ordered) {
                if (item != null) {
                    items.add(inline(item.toString(), holes));
                }
                item = new StringBuilder(m.group(2));
                i++;
            } else if (line.isBlank()) {
                int j = i + 1;
                while (j < lines.length && lines[j].isBlank()) {
                    j++;
                }
                Matcher next = j < lines.length ? ITEM.matcher(lines[j]) : null;
                boolean more = next != null && next.matches() && Character.isDigit(next.group(1).charAt(0)) == ordered;
                boolean indented = j < lines.length && lines[j].startsWith("  ");
                if (!more && !indented) {
                    break;
                }
                i = j;
            } else if (m.matches() || FENCE.matcher(line).matches() || HEADING.matcher(line).matches()) {
                break;
            } else {
                item.append(' ').append(line.trim());
                i++;
            }
        }
        if (item != null) {
            items.add(inline(item.toString(), holes));
        }
        Map<String, Object> b = new LinkedHashMap<>();
        b.put("type", "list");
        b.put("ordered", ordered);
        b.put("items", items);
        out.add(b);
        return i;
    }

    /** Adds the waiting paragraph lines as one paragraph, and empties them. */
    private static void paragraph(List<Map<String, Object>> out, List<String> para, IntFunction<String> holes) {
        if (para.isEmpty()) {
            return;
        }
        String text = inline(String.join(" ", para), holes);
        para.clear();
        if (!text.isEmpty()) {
            Map<String, Object> b = new LinkedHashMap<>();
            b.put("type", "paragraph");
            b.put("text", text);
            out.add(b);
        }
    }

    /**
     * Builds a code block.
     *
     * @param code the code, kept as written
     * @param language the language's name
     * @return the block
     */
    static Map<String, Object> code(String code, String language) {
        Map<String, Object> b = new LinkedHashMap<>();
        b.put("type", "code");
        b.put("code", code);
        b.put("language", language);
        return b;
    }

    /**
     * Removes the indent that every line of a code text shares, and blank
     * lines at its start and end.
     *
     * @param code the code
     * @return the code without the shared indent
     */
    static String dedent(String code) {
        List<String> lines = new ArrayList<>(List.of(code.replace("\t", "    ").split("\n", -1)));
        while (!lines.isEmpty() && lines.get(0).isBlank()) {
            lines.remove(0);
        }
        while (!lines.isEmpty() && lines.get(lines.size() - 1).isBlank()) {
            lines.remove(lines.size() - 1);
        }
        int indent = Integer.MAX_VALUE;
        for (String l : lines) {
            if (!l.isBlank()) {
                indent = Math.min(indent, l.length() - l.stripLeading().length());
            }
        }
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < lines.size(); i++) {
            String l = lines.get(i);
            b.append(l.isBlank() ? "" : l.substring(Math.min(indent, l.length())).stripTrailing());
            if (i + 1 < lines.size()) {
                b.append('\n');
            }
        }
        return b.toString();
    }

    /**
     * Converts Markdown inline text into the inline subset, with white space
     * collapsed.
     *
     * @param s the text, with holes
     * @param holes renders hole number {@code i}
     * @return the inline text
     */
    static String inline(String s, IntFunction<String> holes) {
        return span(s, holes).replaceAll("\\s+", " ").trim();
    }

    /** Converts one run of inline Markdown. */
    private static String span(String s, IntFunction<String> holes) {
        StringBuilder out = new StringBuilder();
        int i = 0;
        int n = s.length();
        while (i < n) {
            char c = s.charAt(i);
            if (c == '\\' && i + 1 < n && isPunct(s.charAt(i + 1))) {
                out.append(Docs.escape(String.valueOf(s.charAt(i + 1))));
                i += 2;
            } else if (c == OPEN) {
                int end = s.indexOf(CLOSE, i);
                out.append(holes.apply(Integer.parseInt(s.substring(i + 1, end))));
                i = end + 1;
            } else if (c == '`') {
                int k = run(s, i, '`');
                int close = closingRun(s, i + k, k);
                if (close < 0) {
                    out.append("\\`".repeat(k));
                    i += k;
                } else {
                    String code = s.substring(i + k, close).replace('\n', ' ');
                    if (code.length() > 2 && code.startsWith(" ") && code.endsWith(" ")) {
                        code = code.substring(1, code.length() - 1);
                    }
                    out.append('`').append(code.replace("`", "'")).append('`');
                    i = close + k;
                }
            } else if ((s.startsWith("**", i) || s.startsWith("__", i)) && s.indexOf(s.substring(i, i + 2), i + 2) > i + 2) {
                int close = s.indexOf(s.substring(i, i + 2), i + 2);
                out.append("**").append(span(s.substring(i + 2, close), holes)).append("**");
                i = close + 2;
            } else if ((c == '*' || (c == '_' && (i == 0 || !Character.isLetterOrDigit(s.charAt(i - 1)))))
                    && emphasisEnd(s, i) > i + 1) {
                int close = emphasisEnd(s, i);
                out.append('*').append(span(s.substring(i + 1, close), holes)).append('*');
                i = close + 1;
            } else if (c == '[' && linkEnd(s, i) > 0) {
                int labelEnd = matching(s, i, '[', ']');
                int urlEnd = s.indexOf(')', labelEnd + 2);
                String label = span(s.substring(i + 1, labelEnd), holes);
                String url = s.substring(labelEnd + 2, urlEnd).trim();
                int space = url.indexOf(' ');
                if (space > 0) {
                    url = url.substring(0, space);
                }
                if (url.matches("^(https?|mailto):.*")) {
                    out.append('[').append(label).append("](").append(url).append(')');
                } else {
                    out.append(label);
                }
                i = urlEnd + 1;
            } else if (c == '<' && AUTOLINK.matcher(s.substring(i)).find()) {
                Matcher m = AUTOLINK.matcher(s.substring(i));
                m.find();
                String url = m.group(1);
                out.append('[').append(Docs.escape(url)).append("](").append(url).append(')');
                i += m.end();
            } else {
                out.append(Docs.escape(String.valueOf(c)));
                i++;
            }
        }
        return out.toString();
    }

    /** Reports whether a character may follow a backslash as an escape. */
    private static boolean isPunct(char c) {
        return "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~".indexOf(c) >= 0;
    }

    /** Counts a run of one character from a place. */
    private static int run(String s, int i, char c) {
        int k = 0;
        while (i + k < s.length() && s.charAt(i + k) == c) {
            k++;
        }
        return k;
    }

    /** Finds a run of exactly {@code k} backticks from a place, or -1. */
    private static int closingRun(String s, int from, int k) {
        int i = from;
        while (i < s.length()) {
            if (s.charAt(i) == '`') {
                int r = run(s, i, '`');
                if (r == k) {
                    return i;
                }
                i += r;
            } else {
                i++;
            }
        }
        return -1;
    }

    /** Finds the closing mark of a single emphasis that opens at {@code i}, or -1. */
    private static int emphasisEnd(String s, int i) {
        char c = s.charAt(i);
        if (i + 1 >= s.length() || Character.isWhitespace(s.charAt(i + 1)) || s.charAt(i + 1) == c) {
            return -1;
        }
        for (int j = i + 1; j < s.length(); j++) {
            if (s.charAt(j) == c && !Character.isWhitespace(s.charAt(j - 1))
                    && (c == '*' || j + 1 >= s.length() || !Character.isLetterOrDigit(s.charAt(j + 1)))) {
                return j;
            }
        }
        return -1;
    }

    /** Returns the end of a {@code [label](url)} link that opens at {@code i}, or -1. */
    private static int linkEnd(String s, int i) {
        int labelEnd = matching(s, i, '[', ']');
        if (labelEnd < 0 || labelEnd + 1 >= s.length() || s.charAt(labelEnd + 1) != '(') {
            return -1;
        }
        return s.indexOf(')', labelEnd + 2);
    }

    /** Finds the bracket that closes the one at {@code i}, or -1. */
    private static int matching(String s, int i, char open, char close) {
        int depth = 0;
        for (int j = i; j < s.length(); j++) {
            char c = s.charAt(j);
            if (c == '\\') {
                j++;
            } else if (c == open) {
                depth++;
            } else if (c == close && --depth == 0) {
                return j;
            }
        }
        return -1;
    }
}
