// The plugin `spring-mvc`, which will show Spring MVC handler methods as entry
// points (docs/plans/phase-6-kotlin.md). The Java adapter's manifest owns the
// name, so a Kotlin project writes `adapter: kotlin` beside it. A stub until
// its step writes it.

package acu.adapter.kotlin.plugins

import acu.adapter.kotlin.Request

/** Stands in for the plugin that finds Spring MVC's request handlers. */
object SpringMvc : Plugin {
  /** The plugin's name, `spring-mvc`. */
  override val name = "spring-mvc"

  /** Refuses the run until the plugin's step writes it. */
  override fun entryPoints(req: Request): List<Map<String, Any?>> = notYet()
}
