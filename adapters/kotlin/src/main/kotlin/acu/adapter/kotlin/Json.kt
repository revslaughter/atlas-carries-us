// Reads and writes JSON with the standard library alone: the request on
// standard input, and the document on standard output.

package acu.adapter.kotlin

/**
 * Reads JSON text into maps, lists, strings, numbers and booleans, and writes
 * them back with two-space indents, as the other adapters' golden files hold
 * them.
 *
 * Maps keep the order of their keys, so the writer prints fields in the order
 * that the adapter puts them.
 */
object Json {
  /**
   * Reads one JSON value from a text.
   *
   * @return a [Map], [List], [String], [Long], [Double], [Boolean], or null
   * @throws IllegalArgumentException when the text holds no valid JSON
   */
  fun parse(text: String): Any? {
    val r = Reader(text)
    r.space()
    val v = r.value()
    r.space()
    if (r.at != text.length) throw r.error("more text after the value")
    return v
  }

  /** Walks through one JSON text. */
  private class Reader(val text: String) {
    /** The reader's place in [text]. */
    var at = 0

    /** Builds the error for a fault at the reader's place. */
    fun error(what: String) = IllegalArgumentException("$what at offset $at")

    /** Skips white space. */
    fun space() {
      while (at < text.length && text[at] in " \t\r\n") at++
    }

    /** Reads the value that starts at the reader's place. */
    fun value(): Any? {
      if (at >= text.length) throw error("the text ends early")
      return when (text[at]) {
        '{' -> obj()
        '[' -> arr()
        '"' -> str()
        't' -> word("true", true)
        'f' -> word("false", false)
        'n' -> word("null", null)
        else -> num()
      }
    }

    /** Reads a literal word and returns its value. */
    fun word(w: String, v: Any?): Any? {
      if (!text.startsWith(w, at)) throw error("an unknown word")
      at += w.length
      return v
    }

    /** Reads an object. */
    fun obj(): Map<String, Any?> {
      val m = LinkedHashMap<String, Any?>()
      at++
      space()
      if (at < text.length && text[at] == '}') {
        at++
        return m
      }
      while (true) {
        space()
        if (at >= text.length || text[at] != '"') throw error("a key must be a string")
        val k = str()
        space()
        if (at >= text.length || text[at] != ':') throw error("a colon must follow a key")
        at++
        space()
        m[k] = value()
        space()
        if (at >= text.length) throw error("the object never ends")
        if (text[at] == ',') {
          at++
          continue
        }
        if (text[at] == '}') {
          at++
          return m
        }
        throw error("a comma or a brace must follow a value")
      }
    }

    /** Reads an array. */
    fun arr(): List<Any?> {
      val l = ArrayList<Any?>()
      at++
      space()
      if (at < text.length && text[at] == ']') {
        at++
        return l
      }
      while (true) {
        space()
        l.add(value())
        space()
        if (at >= text.length) throw error("the array never ends")
        if (text[at] == ',') {
          at++
          continue
        }
        if (text[at] == ']') {
          at++
          return l
        }
        throw error("a comma or a bracket must follow a value")
      }
    }

    /** Reads a string, with its escapes. */
    fun str(): String {
      val b = StringBuilder()
      at++
      while (true) {
        if (at >= text.length) throw error("the string never ends")
        val c = text[at++]
        when (c) {
          '"' -> return b.toString()
          '\\' -> {
            if (at >= text.length) throw error("the string never ends")
            when (val e = text[at++]) {
              '"', '\\', '/' -> b.append(e)
              'b' -> b.append('\b')
              'f' -> b.append('\u000c')
              'n' -> b.append('\n')
              'r' -> b.append('\r')
              't' -> b.append('\t')
              'u' -> {
                if (at + 4 > text.length) throw error("a short unicode escape")
                b.append(text.substring(at, at + 4).toInt(16).toChar())
                at += 4
              }
              else -> throw error("an unknown escape")
            }
          }
          else -> b.append(c)
        }
      }
    }

    /** Reads a number: a [Long] when it has no fraction or exponent, else a [Double]. */
    fun num(): Any {
      val start = at
      while (at < text.length && text[at] in "+-0123456789.eE") at++
      val n = text.substring(start, at)
      if (n.isEmpty()) throw error("an unexpected character")
      return try {
        if (n.any { it in ".eE" }) n.toDouble() else n.toLong()
      } catch (e: NumberFormatException) {
        throw error("a malformed number")
      }
    }
  }

  /** Writes a value as JSON with two-space indents and a final line break. */
  fun write(value: Any?): String {
    val b = StringBuilder()
    write(b, value, "")
    return b.append('\n').toString()
  }

  /** Writes one value at the given indent. */
  private fun write(b: StringBuilder, v: Any?, indent: String) {
    when (v) {
      null -> b.append("null")
      is String -> quote(b, v)
      is Boolean, is Int, is Long -> b.append(v)
      is Double -> b.append(if (v % 1 == 0.0 && Math.abs(v) < 1e15) v.toLong().toString() else v.toString())
      is Map<*, *> -> {
        if (v.isEmpty()) {
          b.append("{}")
          return
        }
        val inner = "$indent  "
        b.append("{\n")
        var i = 0
        for ((k, x) in v) {
          b.append(inner)
          quote(b, k.toString())
          b.append(": ")
          write(b, x, inner)
          b.append(if (++i < v.size) ",\n" else "\n")
        }
        b.append(indent).append('}')
      }
      is List<*> -> {
        if (v.isEmpty()) {
          b.append("[]")
          return
        }
        val inner = "$indent  "
        b.append("[\n")
        for ((i, x) in v.withIndex()) {
          b.append(inner)
          write(b, x, inner)
          b.append(if (i + 1 < v.size) ",\n" else "\n")
        }
        b.append(indent).append(']')
      }
      else -> throw IllegalArgumentException("no JSON form for ${v.javaClass}")
    }
  }

  /** Writes a string in quotes, with JSON's escapes. */
  private fun quote(b: StringBuilder, s: String) {
    b.append('"')
    for (c in s) {
      when (c) {
        '"' -> b.append("\\\"")
        '\\' -> b.append("\\\\")
        '\n' -> b.append("\\n")
        '\r' -> b.append("\\r")
        '\t' -> b.append("\\t")
        '\b' -> b.append("\\b")
        '\u000c' -> b.append("\\f")
        else -> if (c < ' ') b.append(String.format("\\u%04x", c.code)) else b.append(c)
      }
    }
    b.append('"')
  }
}
