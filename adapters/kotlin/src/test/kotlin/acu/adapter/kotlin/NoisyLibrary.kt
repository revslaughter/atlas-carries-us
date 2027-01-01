// A test program that runs the adapter's own entry point beside a library
// that prints a warning on System.out; ProgramIT starts it.

package acu.adapter.kotlin

/** Runs the adapter while a stand-in library prints a warning. */
object NoisyLibrary {
  /** The line that the stand-in library prints. */
  const val WARNING = "warning: a library prints on System.out"

  /** Prints at the program's end, after the adapter has claimed standard output, then runs the adapter. */
  @JvmStatic
  fun main(args: Array<String>) {
    Runtime.getRuntime().addShutdownHook(Thread { println(WARNING) })
    acu.adapter.kotlin.main(args)
  }
}
