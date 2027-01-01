// Runs the Kotlin adapter: a protocol-1 request on standard input, or flags
// for a run by hand, and one document on standard output.

package acu.adapter.kotlin

import acu.adapter.kotlin.plugins.Plugins
import java.io.IOException
import java.io.InputStream
import java.io.PrintStream
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.nio.file.Path
import java.time.Instant
import java.time.temporal.ChronoUnit
import kotlin.system.exitProcess

/** The program's name, which starts every message. */
const val NAME = "acu-adapter-kotlin"

/** The adapter's version. */
const val VERSION = "0.1.0"

/** Returns the text that `-help` prints. */
fun help(): String =
  buildString {
    append("Usage: $NAME [--root DIR] [--repo-root DIR] [--include GLOB] [--exclude GLOB]\n")
    append("                          [--tests GLOB] [--plugin NAME] [--out FILE]\n\n")
    append("Reads Kotlin code and writes an Atlas Carries Us document. Without --root, it reads a\n")
    append("protocol-1 request from standard input (docs/adapters.md).\n\n")
    append("Plugins: ${Plugins.ALL.joinToString(", ") { it.name }}. None of them works yet.\n\n")
    append("Limits:\n")
    Extractor.LIMITS.forEachIndexed { i, l -> append("  ${i + 1}. $l\n") }
  }

/** Reads a request, runs the adapter and writes the document. */
fun main(args: Array<String>) {
  exitProcess(run(args, System.`in`, claimStandardOutput(), PrintStream(System.err, true, StandardCharsets.UTF_8)))
}

/**
 * Keeps standard output for the document: returns it, and points `System.out`
 * at standard error, so that a library that prints cannot spoil the JSON.
 */
fun claimStandardOutput(): PrintStream {
  val real = System.out
  System.setOut(System.err)
  return real
}

/** Runs the adapter and returns the exit code: 0, 2 for a request that it refuses, or 1 for a run that failed. */
fun run(args: Array<String>, input: InputStream, output: PrintStream, err: PrintStream): Int {
  try {
    val flags = LinkedHashMap<String, Any?>()
    val include = ArrayList<Any?>()
    val exclude = ArrayList<Any?>()
    val tests = ArrayList<Any?>()
    val plugins = ArrayList<Any?>()
    var out: String? = null
    var i = 0
    while (i < args.size) {
      val a = args[i]
      if (a == "-help" || a == "--help" || a == "-h") {
        output.print(help())
        return 0
      }
      if (i + 1 >= args.size) {
        err.println("$NAME: the flag $a needs a value; see -help.")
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
          err.println("$NAME: the flag $a is unknown; see -help.")
          return 2
        }
      }
      i++
    }
    val needsRoot = flags.containsKey("repoRoot") || listOf(include, exclude, tests, plugins).any { it.isNotEmpty() }
    if (needsRoot && !flags.containsKey("root")) {
      err.println("$NAME: the flags for a run by hand need --root; add it, or pipe a request without them.")
      return 2
    }
    val request: Map<String, Any?> =
      if (flags.containsKey("root")) {
        linkedMapOf(
          "protocol" to 1L, "root" to flags["root"], "repoRoot" to (flags["repoRoot"] ?: flags["root"]),
          "include" to include, "exclude" to exclude, "tests" to tests, "entryPoints" to plugins,
        )
      } else {
        val parsed = try {
          Json.parse(String(input.readAllBytes(), StandardCharsets.UTF_8))
        } catch (e: IllegalArgumentException) {
          err.println("$NAME: standard input holds no JSON request (${e.message}); pipe a protocol-1 request, or pass --root.")
          return 2
        }
        if (parsed !is Map<*, *>) {
          err.println("$NAME: standard input holds no JSON object; pipe a protocol-1 request.")
          return 2
        }
        @Suppress("UNCHECKED_CAST")
        parsed as Map<String, Any?>
      }
    val doc = try {
      Extractor.extract(Request.of(request), Instant.now().truncatedTo(ChronoUnit.SECONDS).toString())
    } catch (e: IllegalArgumentException) {
      err.println("$NAME: ${e.message}.")
      return 2
    }
    val bytes = Json.write(doc).toByteArray(StandardCharsets.UTF_8)
    if (out != null) {
      Files.write(Path.of(out), bytes)
    } else {
      output.write(bytes)
      if (output.checkError()) {
        err.println("$NAME: standard output refused the document; check the program that reads it.")
        return 1
      }
    }
    return 0
  } catch (e: IOException) {
    err.println("$NAME: the run failed ($e); check the request's folders and options.")
    return 1
  } catch (e: RuntimeException) {
    err.println("$NAME: the run failed ($e); check the request's folders and options.")
    return 1
  }
}
