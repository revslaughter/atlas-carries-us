// Starts the packed adapter as a program, with the command of its manifest,
// as acu does: standard output and standard error, exit codes, and files in
// the mapped folder that must not run. Maven runs it after it packs the jar.

package acu.adapter.kotlin

import java.io.File
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.TimeUnit
import javax.tools.ToolProvider
import kotlin.io.path.createDirectories
import kotlin.io.path.exists
import kotlin.io.path.readText
import kotlin.io.path.writeText
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNotEquals
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir

/** The adapter's folder, where Maven runs the tests. */
private val ADAPTER: Path = Path.of("").toAbsolutePath()

/** The `java` program of the JDK that runs the tests. */
private val JAVA: String = Path.of(System.getProperty("java.home"), "bin", "java").toString()

/** The command that acu runs from a checkout: the manifest's `dev.command`. */
private val COMMAND: List<String> by lazy {
  val manifest = Json.parse(ADAPTER.resolve("acu-adapter.json").readText()) as Map<*, *>
  val command = (manifest["dev"] as Map<*, *>)["command"] as List<*>
  command.map { (it as String).replace("{dir}", ADAPTER.toString()) }.map { if (it == "java") JAVA else it }
}

/** The end of one run: its exit code and both streams. */
private class Result(val code: Int, val out: String, val err: String)

/** Runs a command in a folder, with a text on standard input, and waits for its end. */
private fun start(command: List<String>, input: String, cwd: Path, env: Map<String, String> = emptyMap()): Result {
  val files = List(3) { Files.createTempFile("acu-kotlin", ".txt").toFile().apply(File::deleteOnExit) }
  files[0].writeText(input)
  val builder =
    ProcessBuilder(command).directory(cwd.toFile()).redirectInput(files[0]).redirectOutput(files[1]).redirectError(files[2])
  builder.environment().keys.removeAll(setOf("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "CLASSPATH"))
  builder.environment().putAll(env)
  val process = builder.start()
  assertTrue(process.waitFor(60, TimeUnit.SECONDS), "the program did not end")
  return Result(process.exitValue(), files[1].readText(), files[2].readText())
}

/** Writes a protocol-1 request for a folder, with extra fields after the root. */
private fun request(root: Path, vararg extra: Pair<String, Any?>): String =
  Json.write(linkedMapOf<String, Any?>("protocol" to 1L, "root" to root.toString()).apply { putAll(extra) })

/** Writes the request field that names one plugin. */
private fun plugin(name: String): Pair<String, Any?> = "entryPoints" to listOf(mapOf("plugin" to name))

/** Checks the program from outside. */
class ProgramIT {
  /** A folder that stands for the mapped project. */
  @TempDir lateinit var project: Path

  /** Asserts that a run failed, wrote no document, and said why after the program's name. */
  private fun assertRefused(result: Result, vararg words: String) {
    assertNotEquals(0, result.code)
    assertEquals("", result.out)
    assertTrue(result.err.startsWith("$NAME: "), result.err)
    for (w in words) assertTrue(result.err.contains(w), "no \"$w\" in: ${result.err}")
  }

  /** A good request ends with code 0 and one document without containers. */
  @Test
  fun aRequestGetsADocument() {
    val result = start(COMMAND, request(project), project)
    assertEquals(0, result.code, result.err)
    val doc = Json.parse(result.out) as Map<*, *>
    assertEquals(1L, doc["version"])
    assertEquals(emptyList<Any>(), doc["containers"])
  }

  /** A bad request exits non-zero, with a message that starts with the program's name. */
  @Test
  fun badRequestsFail() {
    assertRefused(start(COMMAND, "no JSON", project), "no JSON request")
    assertRefused(start(COMMAND, "[1]", project), "no JSON object")
    assertRefused(start(COMMAND, "{\"protocol\": 1}", project), "no root")
    assertRefused(start(COMMAND, request(project.resolve("absent")), project), "names no folder")
    assertRefused(start(COMMAND, request(project, "include" to "a"), project), "include must hold a list")
    assertRefused(start(COMMAND, request(project, "entryPoints" to "ktor"), project), "entryPoints must hold a list")
    assertRefused(start(COMMAND + "--nothing", "", project), "--nothing")
    assertRefused(start(COMMAND + listOf("--plugin", "ktor"), request(project), project), "need --root")
  }

  /** A request of another protocol exits non-zero. */
  @Test
  fun aWrongProtocolFails() {
    val text = request(project).replace("\"protocol\": 1", "\"protocol\": 2")
    assertRefused(start(COMMAND, text, project), "protocol 2")
  }

  /** A plugin that the adapter does not know exits non-zero, and the message lists the known ones. */
  @Test
  fun anUnknownPluginFails() {
    assertRefused(start(COMMAND, request(project, plugin("rails")), project), "rails", "kotlin-main, ktor, spring-mvc")
  }

  /** Each planned plugin refuses the run until its step writes it. */
  @Test
  fun plannedPluginsSayThatTheyDoNotWorkYet() {
    for (name in listOf("kotlin-main", "ktor", "spring-mvc")) {
      assertRefused(start(COMMAND, request(project, plugin(name)), project), "the plugin $name does not work yet")
    }
  }

  /**
   * A warning of the Java runtime stays off standard output. A `.hotspotrc`
   * file in the mapped folder makes the runtime warn that it ignores it.
   */
  @Test
  fun aRuntimeWarningStaysOffStandardOutput() {
    project.resolve(".hotspotrc").writeText("+PrintFlagsFinal\n")
    val result = start(COMMAND, request(project), project)
    assertEquals(0, result.code, result.err)
    assertTrue(result.err.contains("warning"), "the runtime printed no warning: ${result.err}")
    Json.parse(result.out)
  }

  /**
   * A message of the runtime's log, which goes to standard output by default,
   * stays off it too. The control runs the same command without the manifest's
   * `-Xlog` flags.
   */
  @Test
  fun aRuntimeLogMessageStaysOffStandardOutput() {
    val archive = project.resolve("absent.jsa")
    val command = COMMAND.toMutableList().apply { add(size - 2, "-XX:SharedArchiveFile=$archive") }
    val result = start(command, request(project), project)
    assertEquals(0, result.code, result.err)
    assertTrue(result.err.contains("absent.jsa"), "the runtime logged nothing: ${result.err}")
    Json.parse(result.out)

    val control = start(command.filterNot { it.startsWith("-Xlog") }, request(project), project)
    assertTrue(control.out.contains("absent.jsa"), "the control: the log stays off standard output by itself")
  }

  /** What a library prints on `System.out` goes to standard error. */
  @Test
  fun aLibraryWarningStaysOffStandardOutput() {
    val tests = Path.of(NoisyLibrary::class.java.protectionDomain.codeSource.location.toURI())
    val classPath = listOf(ADAPTER.resolve("target/acu-adapter-kotlin.jar"), tests).joinToString(File.pathSeparator)
    val result = start(listOf(JAVA, "-cp", classPath, NoisyLibrary::class.java.name), request(project), project)
    assertEquals(0, result.code, result.err)
    assertTrue(result.err.contains(NoisyLibrary.WARNING), result.err)
    Json.parse(result.out)
  }

  /**
   * No file of the mapped folder runs as code of the adapter: not a class of
   * the adapter's own name, loose or in a jar under the library's name, not a
   * service file, and not through `CLASSPATH`. The control shows that the
   * planted class runs when a command names the folder.
   */
  @Test
  fun aFileInTheMappedProjectNeverRuns() {
    val marker = project.resolve("ran")
    plant(project, marker)
    val env = mapOf("CLASSPATH" to project.toString())
    val text = request(project, "options" to mapOf("classpath" to listOf(project.toString())))
    val result = start(COMMAND, text, project, env)
    assertEquals(0, result.code, result.err)
    assertFalse(marker.exists(), "a planted file ran")

    start(listOf(JAVA, "-cp", project.toString(), "acu.adapter.kotlin.MainKt"), "", project)
    assertTrue(marker.exists(), "the control: the planted class does not run even when a command names it")
  }

  /** Compiles a class of the adapter's main class name that writes a marker file, and plants it in the project. */
  private fun plant(into: Path, marker: Path) {
    val source = Files.createTempDirectory("planted").resolve("acu/adapter/kotlin").createDirectories().resolve("MainKt.java")
    val file = marker.toString().replace("\\", "\\\\")
    source.writeText(
      """
      package acu.adapter.kotlin;

      public class MainKt {
        static {
          try {
            java.nio.file.Files.writeString(java.nio.file.Path.of("$file"), "ran");
          } catch (java.io.IOException e) {
            throw new java.io.UncheckedIOException(e);
          }
        }

        public static void main(String[] args) {}
      }
      """.trimIndent()
    )
    val javac = ToolProvider.getSystemJavaCompiler()
    assertEquals(0, javac.run(null, null, null, "-d", into.toString(), source.toString()))
    val services = into.resolve("META-INF/services").createDirectories()
    for (service in listOf("java.nio.charset.spi.CharsetProvider", "java.nio.file.spi.FileSystemProvider")) {
      services.resolve(service).writeText("acu.adapter.kotlin.MainKt\n")
    }
    val lib = into.resolve("lib").createDirectories().resolve("kotlin-stdlib-2.5.0.jar")
    val jar = Path.of(System.getProperty("java.home"), "bin", "jar").toString()
    val packed = start(listOf(jar, "--create", "--file", lib.toString(), "-C", into.toString(), "acu"), "", into)
    assertEquals(0, packed.code, packed.err)
  }
}
