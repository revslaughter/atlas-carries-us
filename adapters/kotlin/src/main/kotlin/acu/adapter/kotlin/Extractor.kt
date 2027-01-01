// Builds the document of one run. This version reads no source file: its
// containers, symbols and edges stay empty, and a note says so.

package acu.adapter.kotlin

import acu.adapter.kotlin.plugins.Plugins
import java.nio.file.Files

/** Maps the code that a request names. */
object Extractor {
  /** The limits of every run, which the output's notes and the help text list. */
  val LIMITS =
    listOf("This version of the adapter reads no source file, so the map holds no container, symbol or edge.")

  /**
   * Builds the document of one run.
   *
   * @param generated the time of the run, or an empty text in a golden file
   * @throws IllegalArgumentException when the root names no folder, or a
   *   plugin is unknown or does not work yet
   */
  fun extract(req: Request, generated: String): Map<String, Any?> {
    if (!Files.isDirectory(req.root)) {
      throw IllegalArgumentException("the root ${req.root} names no folder; give a folder that exists")
    }
    val entryPoints = Plugins.run(req)
    val adapter =
      linkedMapOf(
        "name" to "kotlin",
        "version" to VERSION,
        "language" to "kotlin",
        "root" to req.repoPath(req.root),
        "notes" to LIMITS,
      )
    val meta =
      linkedMapOf(
        "schemaVersion" to 1,
        "tool" to linkedMapOf("name" to NAME, "version" to VERSION),
        "generated" to generated,
        "languages" to listOf("kotlin"),
        "adapters" to listOf(adapter),
      )
    val doc =
      linkedMapOf(
        "version" to 1,
        "meta" to meta,
        "containers" to emptyList<Any?>(),
        "symbols" to emptyList<Any?>(),
        "edges" to emptyList<Any?>(),
      )
    if (entryPoints.isNotEmpty()) doc["entryPoints"] = entryPoints
    return doc
  }
}
