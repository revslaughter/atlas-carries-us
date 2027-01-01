// The plugin `ktor`, which will show Ktor routes as entry points
// (docs/plans/phase-6-kotlin.md). A stub until its step writes it.

package acu.adapter.kotlin.plugins

import acu.adapter.kotlin.Request

/** Stands in for the plugin that finds Ktor's routes. */
object Ktor : Plugin {
  /** The plugin's name, `ktor`. */
  override val name = "ktor"

  /** Refuses the run until the plugin's step writes it. */
  override fun entryPoints(req: Request): List<Map<String, Any?>> = notYet()
}
