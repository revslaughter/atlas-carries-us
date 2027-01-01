// Holds what the entry-point plugins share: their contract, the list of the
// planned ones, and the error for a name that the adapter cannot run.

package acu.adapter.kotlin.plugins

import acu.adapter.kotlin.Request

/** Finds one kind of entry point. */
interface Plugin {
  /** The name that `entryPoints` in atlas.yaml gives. */
  val name: String

  /**
   * Returns the entry points of one request, in the schema's shape.
   *
   * @throws IllegalArgumentException when the plugin cannot run
   */
  fun entryPoints(req: Request): List<Map<String, Any?>>

  /** Refuses the run, for a plugin that no step has written yet. */
  fun notYet(): Nothing =
    throw IllegalArgumentException(
      "the plugin $name does not work yet; remove it from entryPoints in atlas.yaml"
    )
}

/** The adapter's planned plugins. */
object Plugins {
  /** Every planned plugin, sorted by name. */
  val ALL: List<Plugin> = listOf(KotlinMain, Ktor, SpringMvc)

  /**
   * Runs the plugins that a request names.
   *
   * @throws IllegalArgumentException for an unknown name, before any plugin runs,
   *   and for a plugin that cannot run
   */
  fun run(req: Request): List<Map<String, Any?>> {
    val chosen =
      req.plugins.map { name ->
        ALL.firstOrNull { it.name == name }
          ?: throw IllegalArgumentException(
            "the request names the plugin $name, which this adapter does not know; use " +
              ALL.joinToString(", ") { it.name }
          )
      }
    return chosen.flatMap { it.entryPoints(req) }
  }
}
