// Matches slash-separated paths against the glob patterns of a request, with
// the same rules as the other adapters.

package acu.adapter.kotlin

import java.util.concurrent.ConcurrentHashMap

/**
 * Matches paths against glob patterns: `**` matches any number of folders,
 * `*` any run of characters inside one name, and `?` one character.
 */
object Glob {
  /** Patterns already turned into regular expressions. */
  private val cache = ConcurrentHashMap<String, Regex>()

  /** Turns one glob pattern into a regular expression for a whole path. */
  fun compile(glob: String): Regex = cache.computeIfAbsent(glob, ::translate)

  /** Builds the regular expression of a pattern. */
  private fun translate(g: String): Regex {
    val out = StringBuilder("^")
    var i = 0
    while (i < g.length) {
      when {
        g.startsWith("**/", i) -> {
          out.append("(?:.*/)?")
          i += 3
        }
        g.startsWith("/**", i) && i + 3 == g.length -> {
          out.append("(?:/.*)?")
          i += 3
        }
        g.startsWith("**", i) -> {
          out.append(".*")
          i += 2
        }
        g[i] == '*' -> {
          out.append("[^/]*")
          i++
        }
        g[i] == '?' -> {
          out.append("[^/]")
          i++
        }
        else -> {
          out.append(Regex.escape(g[i].toString()))
          i++
        }
      }
    }
    return Regex(out.append('$').toString())
  }

  /** Reports whether a path with forward slashes matches any of the patterns. */
  fun any(path: String, globs: List<String>): Boolean = globs.any { compile(it).matches(path) }
}
