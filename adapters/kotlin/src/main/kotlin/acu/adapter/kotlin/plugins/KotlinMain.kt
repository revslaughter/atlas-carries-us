// The plugin `kotlin-main`, which will show `main` functions as entry points
// (docs/plans/phase-6-kotlin.md). A stub until its step writes it.

package acu.adapter.kotlin.plugins

import acu.adapter.kotlin.Request

/** Stands in for the plugin that finds the program's `main` functions. */
object KotlinMain : Plugin {
  /** The plugin's name, `kotlin-main`. */
  override val name = "kotlin-main"

  /** Refuses the run until the plugin's step writes it. */
  override fun entryPoints(req: Request): List<Map<String, Any?>> = notYet()
}
