// Holds one protocol-1 request: the folders to read, the globs, the
// adapter's options and the entry-point plugins to run.

package acu.adapter.kotlin

import java.nio.file.Path

/**
 * One protocol-1 request, as `acu` writes it to the adapter's standard input
 * (docs/adapters.md).
 *
 * @property repoRoot the repository's root; output paths start there
 * @property root the folder to read
 * @property include globs of files to read, relative to the root; empty means all
 * @property exclude globs of files and folders to leave out
 * @property tests globs of test files; empty means the adapter's defaults
 * @property options the adapter's own options
 * @property plugins the names of the entry-point plugins to run
 */
data class Request(
  val repoRoot: Path,
  val root: Path,
  val include: List<String>,
  val exclude: List<String>,
  val tests: List<String>,
  val options: Map<String, Any?>,
  val plugins: List<String>,
) {
  /** Reads an option that holds a list of strings, or an empty list. */
  fun optionList(key: String): List<String> = strings(options[key], "options.$key")

  /** Reads an option that holds one string or number, or null when it is absent. */
  fun optionText(key: String): String? =
    when (val v = options[key]) {
      null -> null
      is String -> v
      is Long -> v.toString()
      is Double -> if (v % 1 == 0.0) v.toLong().toString() else v.toString()
      else -> throw IllegalArgumentException("options.$key must hold a string")
    }

  /**
   * Turns an absolute path into a repository-relative one with forward
   * slashes, or "." for the repository's root itself.
   */
  fun repoPath(p: Path): String {
    val s = repoRoot.relativize(p.toAbsolutePath().normalize()).toString().replace('\\', '/')
    return s.ifEmpty { "." }
  }

  /** Builds requests from their JSON form. */
  companion object {
    /**
     * Builds a request from its JSON form.
     *
     * @throws IllegalArgumentException when a field has the wrong shape
     */
    fun of(json: Map<String, Any?>): Request {
      val protocol = json["protocol"]
      if (protocol != 1L) {
        throw IllegalArgumentException(
          "the request speaks protocol $protocol; this adapter speaks protocol 1 only"
        )
      }
      val root = text(json, "root")
      val repoRoot = if (json.containsKey("repoRoot")) text(json, "repoRoot") else root
      val plugins = ArrayList<String>()
      val eps = json["entryPoints"]
      if (eps != null) {
        if (eps !is List<*>) throw IllegalArgumentException("entryPoints must hold a list")
        for (o in eps) {
          val p = (o as? Map<*, *>)?.get("plugin") as? String
            ?: throw IllegalArgumentException("each entry in entryPoints needs a plugin name")
          plugins.add(p)
        }
      }
      val options = json["options"]
      if (options != null && options !is Map<*, *>) {
        throw IllegalArgumentException("options must hold an object")
      }
      @Suppress("UNCHECKED_CAST")
      return Request(
        Path.of(repoRoot).toAbsolutePath().normalize(),
        Path.of(root).toAbsolutePath().normalize(),
        strings(json["include"], "include"),
        strings(json["exclude"], "exclude"),
        strings(json["tests"], "tests"),
        (options as Map<String, Any?>?) ?: emptyMap(),
        plugins,
      )
    }

    /** Reads a required text field. */
    private fun text(json: Map<String, Any?>, key: String): String {
      val v = json[key]
      if (v is String && v.isNotEmpty()) return v
      throw IllegalArgumentException("the request gives no $key")
    }

    /** Reads a list of strings, or an empty list when the value is absent. */
    fun strings(v: Any?, what: String): List<String> {
      if (v == null) return emptyList()
      if (v !is List<*>) throw IllegalArgumentException("$what must hold a list of strings")
      return v.map { it as? String ?: throw IllegalArgumentException("$what must hold a list of strings") }
    }
  }
}
