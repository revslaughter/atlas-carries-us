// Turns the Markdown of a KDoc comment into the data format's blocks and
// inline subset. KDoc links such as [Book] reach a resolver that the caller
// gives.

package acu.adapter.kotlin

/**
 * Converts Markdown to blocks (paragraphs, lists, fenced and indented code,
 * headings and quotes) and inline text (code spans, emphasis, strong text,
 * web links and KDoc links).
 *
 * @property link maps a KDoc link's target, such as `Book.title`, to a symbol
 *   ID of the map, or null when the target sits outside the map
 */
class Markdown(private val link: (String) -> String?) {
  /** Patterns of the block syntax. */
  private companion object {
    /** A code fence and its info string. */
    val FENCE = Regex("^\\s{0,3}(`{3,}|~{3,})\\s*([^`\\s]*).*$")

    /** An ATX heading. */
    val HEADING = Regex("^\\s{0,3}(#{1,6})\\s+(.*?)\\s*#*\\s*$")

    /** A quote line. */
    val QUOTE = Regex("^\\s{0,3}>\\s?(.*)$")

    /** A list item, bulleted or numbered. */
    val ITEM = Regex("^\\s{0,3}([-*+]|\\d{1,9}[.)])\\s+(.*)$")

    /** A thematic break. */
    val BREAK = Regex("^\\s{0,3}([-*_])(\\s*\\1){2,}\\s*$")

    /** An autolink, such as `<https://example.com>`. */
    val AUTOLINK = Regex("^<((?:https?|mailto):[^\\s<>]+)>")
  }

  /** Converts a Markdown text into blocks. */
  fun blocks(text: String): List<Map<String, Any?>> {
    val out = ArrayList<Map<String, Any?>>()
    val lines = text.split("\n")
    val para = ArrayList<String>()
    var i = 0
    while (i < lines.size) {
      val line = lines[i]
      val fence = FENCE.matchEntire(line)
      val heading = HEADING.matchEntire(line)
      when {
        fence != null -> {
          paragraph(out, para)
          val mark = fence.groupValues[1]
          val lang = fence.groupValues[2]
          val code = StringBuilder()
          i++
          while (i < lines.size && !lines[i].trim().startsWith(mark)) {
            code.append(lines[i]).append('\n')
            i++
          }
          i++
          out.add(code(dedent(code.toString()), lang.ifEmpty { "kotlin" }))
        }
        line.isBlank() || BREAK.matches(line) -> {
          paragraph(out, para)
          i++
        }
        heading != null -> {
          paragraph(out, para)
          out.add(linkedMapOf("type" to "heading", "level" to heading.groupValues[1].length, "text" to inline(heading.groupValues[2])))
          i++
        }
        QUOTE.matches(line) -> {
          paragraph(out, para)
          val q = ArrayList<String>()
          while (i < lines.size) {
            val m = QUOTE.matchEntire(lines[i]) ?: break
            q.add(m.groupValues[1])
            i++
          }
          out.add(linkedMapOf("type" to "quote", "text" to inline(q.joinToString(" "))))
        }
        ITEM.matches(line) -> {
          paragraph(out, para)
          i = list(lines, i, out)
        }
        para.isEmpty() && (line.startsWith("    ") || line.startsWith("\t")) -> {
          val code = StringBuilder()
          while (i < lines.size && (lines[i].isBlank() || lines[i].startsWith("    ") || lines[i].startsWith("\t"))) {
            code.append(lines[i]).append('\n')
            i++
          }
          out.add(code(dedent(code.toString()), "kotlin"))
        }
        else -> {
          para.add(line.trim())
          i++
        }
      }
    }
    paragraph(out, para)
    return out
  }

  /** Reads one list from its first item and adds it; returns the next line. */
  private fun list(lines: List<String>, start: Int, out: MutableList<Map<String, Any?>>): Int {
    var i = start
    val ordered = ITEM.matchEntire(lines[i])!!.groupValues[1][0].isDigit()
    val items = ArrayList<String>()
    var item: StringBuilder? = null
    while (i < lines.size) {
      val line = lines[i]
      val m = ITEM.matchEntire(line)
      if (m != null && m.groupValues[1][0].isDigit() == ordered) {
        item?.let { items.add(inline(it.toString())) }
        item = StringBuilder(m.groupValues[2])
        i++
      } else if (line.isBlank()) {
        var j = i + 1
        while (j < lines.size && lines[j].isBlank()) j++
        val next = if (j < lines.size) ITEM.matchEntire(lines[j]) else null
        val more = next != null && next.groupValues[1][0].isDigit() == ordered
        val indented = j < lines.size && lines[j].startsWith("  ")
        if (!more && !indented) break
        i = j
      } else if (m != null || FENCE.matches(line) || HEADING.matches(line)) {
        break
      } else {
        item!!.append(' ').append(line.trim())
        i++
      }
    }
    item?.let { items.add(inline(it.toString())) }
    out.add(linkedMapOf("type" to "list", "ordered" to ordered, "items" to items))
    return i
  }

  /** Adds the waiting paragraph lines as one paragraph, and empties them. */
  private fun paragraph(out: MutableList<Map<String, Any?>>, para: MutableList<String>) {
    if (para.isEmpty()) return
    val text = inline(para.joinToString(" "))
    para.clear()
    if (text.isNotEmpty()) out.add(linkedMapOf("type" to "paragraph", "text" to text))
  }

  /** Builds a code block. */
  private fun code(code: String, language: String): Map<String, Any?> =
    linkedMapOf("type" to "code", "code" to code, "language" to language)

  /** Converts inline Markdown into the inline subset, with white space collapsed. */
  fun inline(s: String): String = span(s).replace(Regex("\\s+"), " ").trim()

  /** Converts one run of inline Markdown. */
  private fun span(s: String): String {
    val out = StringBuilder()
    var i = 0
    val n = s.length
    while (i < n) {
      val c = s[i]
      when {
        c == '\\' && i + 1 < n && isPunct(s[i + 1]) -> {
          out.append(escape(s[i + 1].toString()))
          i += 2
        }
        c == '`' -> {
          val k = run(s, i, '`')
          val close = closingRun(s, i + k, k)
          if (close < 0) {
            out.append("\\`".repeat(k))
            i += k
          } else {
            var code = s.substring(i + k, close).replace('\n', ' ')
            if (code.length > 2 && code.startsWith(" ") && code.endsWith(" ")) code = code.substring(1, code.length - 1)
            out.append('`').append(code.replace('`', '\'')).append('`')
            i = close + k
          }
        }
        (s.startsWith("**", i) || s.startsWith("__", i)) && s.indexOf(s.substring(i, i + 2), i + 2) > i + 2 -> {
          val close = s.indexOf(s.substring(i, i + 2), i + 2)
          out.append("**").append(span(s.substring(i + 2, close))).append("**")
          i = close + 2
        }
        (c == '*' || (c == '_' && (i == 0 || !s[i - 1].isLetterOrDigit()))) && emphasisEnd(s, i) > i + 1 -> {
          val close = emphasisEnd(s, i)
          out.append('*').append(span(s.substring(i + 1, close))).append('*')
          i = close + 1
        }
        c == '[' && matching(s, i) > i -> i = bracket(s, i, out)
        c == '<' && AUTOLINK.find(s.substring(i)) != null -> {
          val m = AUTOLINK.find(s.substring(i))!!
          val url = m.groupValues[1]
          out.append('[').append(escape(url)).append("](").append(url).append(')')
          i += m.range.last + 1
        }
        else -> {
          out.append(escape(c.toString()))
          i++
        }
      }
    }
    return out.toString()
  }

  /**
   * Converts the bracket that opens at `i`: a web link `[label](url)`, a KDoc
   * link `[label][Target]` or `[Target]`; returns the place after it.
   */
  private fun bracket(s: String, i: Int, out: StringBuilder): Int {
    val labelEnd = matching(s, i)
    val label = s.substring(i + 1, labelEnd)
    if (labelEnd + 1 < s.length && s[labelEnd + 1] == '(') {
      val urlEnd = s.indexOf(')', labelEnd + 2)
      if (urlEnd > 0) {
        val url = s.substring(labelEnd + 2, urlEnd).trim().substringBefore(' ')
        if (url.matches(Regex("^(https?|mailto):.*"))) {
          out.append('[').append(span(label)).append("](").append(url).append(')')
        } else {
          out.append(span(label))
        }
        return urlEnd + 1
      }
    }
    if (labelEnd + 1 < s.length && s[labelEnd + 1] == '[') {
      val targetEnd = matching(s, labelEnd + 1)
      if (targetEnd > labelEnd) {
        out.append(kdocLink(span(label), s.substring(labelEnd + 2, targetEnd)))
        return targetEnd + 1
      }
    }
    out.append(kdocLink(null, label))
    return labelEnd + 1
  }

  /** Writes a KDoc link as a link to a symbol of the map, or as code. */
  private fun kdocLink(label: String?, target: String): String {
    val t = target.trim()
    val id = link(t)
    val shown = label ?: "`${t.replace('`', '\'')}`"
    return if (id != null) "[$shown](sym:$id)" else label ?: shown
  }

  /** Reports whether a character may follow a backslash as an escape. */
  private fun isPunct(c: Char) = c in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"

  /** Counts a run of one character from a place. */
  private fun run(s: String, i: Int, c: Char): Int {
    var k = 0
    while (i + k < s.length && s[i + k] == c) k++
    return k
  }

  /** Finds a run of exactly `k` backticks from a place, or -1. */
  private fun closingRun(s: String, from: Int, k: Int): Int {
    var i = from
    while (i < s.length) {
      if (s[i] == '`') {
        val r = run(s, i, '`')
        if (r == k) return i
        i += r
      } else {
        i++
      }
    }
    return -1
  }

  /** Finds the closing mark of a single emphasis that opens at `i`, or -1. */
  private fun emphasisEnd(s: String, i: Int): Int {
    val c = s[i]
    if (i + 1 >= s.length || s[i + 1].isWhitespace() || s[i + 1] == c) return -1
    for (j in i + 1 until s.length) {
      if (s[j] == c && !s[j - 1].isWhitespace() && (c == '*' || j + 1 >= s.length || !s[j + 1].isLetterOrDigit())) {
        return j
      }
    }
    return -1
  }

  /** Finds the bracket that closes the `[` at `i`, or -1. */
  private fun matching(s: String, i: Int): Int {
    var depth = 0
    var j = i
    while (j < s.length) {
      val c = s[j]
      if (c == '\\') {
        j++
      } else if (c == '[') {
        depth++
      } else if (c == ']' && --depth == 0) {
        return j
      }
      j++
    }
    return -1
  }
}

/** Escapes the characters that the inline subset reserves: `\`, `` ` ``, `*`, `[` and `]`. */
fun escape(s: String): String {
  val b = StringBuilder(s.length)
  for (c in s) {
    if (c in "\\`*[]") b.append('\\')
    b.append(c)
  }
  return b.toString()
}

/**
 * Removes the indent that every line of a code text shares, and blank lines
 * at its start and end.
 */
fun dedent(code: String): String {
  val lines = code.replace("\t", "    ").split("\n").toMutableList()
  while (lines.isNotEmpty() && lines.first().isBlank()) lines.removeAt(0)
  while (lines.isNotEmpty() && lines.last().isBlank()) lines.removeAt(lines.size - 1)
  val indent = lines.filter { it.isNotBlank() }.minOfOrNull { it.length - it.trimStart().length } ?: 0
  return lines.joinToString("\n") { if (it.isBlank()) "" else it.substring(minOf(indent, it.length)).trimEnd() }
}
