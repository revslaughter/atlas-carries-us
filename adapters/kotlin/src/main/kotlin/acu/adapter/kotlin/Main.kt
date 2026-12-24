// Runs the Kotlin adapter: a protocol-1 request on standard input, or flags
// for a run by hand, and one document on standard output.

package acu.adapter.kotlin

import java.io.IOException
import java.io.PrintStream
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.Path
import java.time.Instant
import java.time.temporal.ChronoUnit
import kotlin.system.exitProcess

/** Returns the text that `-help` prints. */
fun help(): String =
  buildString {
    append("Usage: acu-adapter-kotlin [--root DIR] [--repo-root DIR] [--include GLOB] [--exclude GLOB]\n")
    append("                          [--tests GLOB] [--plugin NAME] [--out FILE]\n\n")
    append("Reads Kotlin code with the Kotlin Analysis API and writes an Atlas Carries Us document. Without\n")
    append("--root, it reads a protocol-1 request from standard input (docs/adapters.md).\n\n")
    append("Plugins: ${Plugins.KNOWN.joinToString(", ")}.\n\n")
    append("Options in a request: sourceRoots, sourcepath, classpath, classpathFile, jdkHome.\n\n")
    append("Limits:\n")
    Extractor.LIMITS.forEachIndexed { i, l -> append("  ${i + 1}. $l\n") }
  }

/**
 * Reads a request, runs the adapter and writes the document. The analysis
 * leaves worker threads behind, so the program ends with an explicit exit.
 */
fun main(args: Array<String>) {
  exitProcess(run(args))
}

/** Runs the adapter and returns the exit code. */
fun run(args: Array<String>): Int {
  val err = PrintStream(System.err, true, StandardCharsets.UTF_8)
  var out: String? = null
  try {
    val flags = LinkedHashMap<String, Any?>()
    val include = ArrayList<Any?>()
    val exclude = ArrayList<Any?>()
    val tests = ArrayList<Any?>()
    val plugins = ArrayList<Any?>()
    var i = 0
    while (i < args.size) {
      val a = args[i]
      if (a == "-help" || a == "--help" || a == "-h") {
        print(help())
        return 0
      }
      if (i + 1 >= args.size) {
        err.println("${Extractor.NAME}: the flag $a needs a value; see -help.")
        return 2
      }
      val v = args[++i]
      when (a) {
        "--root" -> flags["root"] = v
        "--repo-root" -> flags["repoRoot"] = v
        "--include" -> include.add(v)
        "--exclude" -> exclude.add(v)
        "--tests" -> tests.add(v)
        "--plugin" -> plugins.add(mapOf("plugin" to v))
        "--out" -> out = v
        else -> {
          err.println("${Extractor.NAME}: the flag $a is unknown; see -help.")
          return 2
        }
      }
      i++
    }
    val request: Map<String, Any?> =
      if (flags.containsKey("root")) {
        linkedMapOf(
          "protocol" to 1L, "root" to flags["root"], "repoRoot" to (flags["repoRoot"] ?: flags["root"]),
          "include" to include, "exclude" to exclude, "tests" to tests, "entryPoints" to plugins,
        )
      } else {
        val text = String(System.`in`.readAllBytes(), StandardCharsets.UTF_8)
        val parsed = try {
          Json.parse(text)
        } catch (e: IllegalArgumentException) {
          err.println("${Extractor.NAME}: standard input holds no JSON request (${e.message}); pipe a protocol-1 request, or pass --root.")
          return 2
        }
        if (parsed !is Map<*, *>) {
          err.println("${Extractor.NAME}: standard input holds no JSON object; pipe a protocol-1 request.")
          return 2
        }
        @Suppress("UNCHECKED_CAST")
        parsed as Map<String, Any?>
      }
    val doc = try {
      Extractor.extract(Request.of(request), dispose = false)
    } catch (e: IllegalArgumentException) {
      err.println("${Extractor.NAME}: ${e.message}.")
      return 2
    }
    @Suppress("UNCHECKED_CAST")
    val meta = doc["meta"] as MutableMap<String, Any?>
    meta["generated"] = Instant.now().truncatedTo(ChronoUnit.SECONDS).toString()
    val bytes = Json.write(doc).toByteArray(StandardCharsets.UTF_8)
    val target = out
    if (target != null) {
      Files.write(Path.of(target), bytes)
    } else {
      System.out.write(bytes)
      System.out.flush()
    }
    return 0
  } catch (e: IOException) {
    err.println("${Extractor.NAME}: the run failed ($e); check the request's folders and options.")
    return 1
  } catch (e: RuntimeException) {
    err.println("${Extractor.NAME}: the run failed ($e); check the request's folders and options.")
    return 1
  }
}
