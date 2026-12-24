// Finds the projects under the root and the files that each holds: their
// build files, their names, their source sets, and which files hold tests.

package acu.adapter.kotlin

import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.extension
import kotlin.io.path.isDirectory
import kotlin.io.path.isRegularFile
import kotlin.io.path.name
import kotlin.io.path.readText

/**
 * One Gradle or Maven project, or the root without a build file.
 *
 * @property dir the project's folder
 * @property rel the folder's path relative to the repository's root
 * @property languageKind "Gradle project", "Maven project" or "project"
 * @property name the project's name, unique in one run
 */
class Project(val dir: Path, val rel: String, val languageKind: String, var name: String)

/**
 * One source file that the session reads.
 *
 * @property abs the file's absolute path
 * @property rel the path relative to the repository's root
 * @property project the nearest project above the file
 * @property sourceSet the source set that the path names, such as `main` or `commonMain`
 * @property test true when the file holds tests: the map shows none of its declarations
 */
class SourceFile(val abs: Path, val rel: String, val project: Project, val sourceSet: String?, val test: Boolean)

/**
 * The files of one run.
 *
 * @property projects every project, sorted by path
 * @property kotlin the Kotlin files, sorted by path, tests included
 * @property java the Java files that serve resolution only
 * @property sourcepath the files of the option `sourcepath`, which resolve names and stay off the map
 * @property skippedSets the source sets left out, by project name
 */
class Layout(
  val projects: List<Project>,
  val kotlin: List<SourceFile>,
  val java: List<Path>,
  val sourcepath: List<Path>,
  val skippedSets: Map<String, Set<String>>,
)

/** Finds the projects and files of a request. */
object Projects {
  /** Folders that hold build output or tools, never code. */
  private val SKIP = setOf("build", "target", "out", "node_modules")

  /** The test globs that apply when the request gives none. */
  val DEFAULT_TESTS = listOf("**/src/test/**", "**/src/*Test/**", "**/*Test.kt", "**/*Tests.kt")

  /** The first words of the source sets of other platforms than the JVM. */
  private val OTHER_PLATFORMS =
    listOf(
      "androidNative", "js", "wasm", "native", "apple", "ios", "macos", "tvos", "watchos", "linux", "mingw", "posix",
    )

  /** A source set in a path: `src/<set>/kotlin/` or `src/<set>/java/`. */
  private val SOURCE_SET = Regex("(?:^|/)src/([^/]+)/(?:kotlin|java)/")

  /** Reads the projects and files under the request's root. */
  fun find(req: Request): Layout {
    val projects = findProjects(req)
    unique(projects.sortedBy { it.rel })
    val rootsOption = req.optionList("sourceRoots")
    val starts = if (rootsOption.isEmpty()) listOf(req.root) else rootsOption.map { req.root.resolve(it).normalize() }
    val tests = req.tests.ifEmpty { DEFAULT_TESTS }
    val kotlin = ArrayList<SourceFile>()
    val java = ArrayList<Path>()
    val skipped = sortedMapOf<String, MutableSet<String>>()
    var rootProject: Project? = null
    for (start in starts) {
      if (!start.isDirectory()) {
        throw IllegalArgumentException("the source root ${req.repoPath(start)} names no folder")
      }
      for (file in walk(start)) {
        val ext = file.extension
        if (ext != "kt" && ext != "java") continue
        val rootRel = req.root.relativize(file).toString().replace('\\', '/')
        if (!kept(rootRel, req)) continue
        val set = SOURCE_SET.find(rootRel)?.groupValues?.get(1)
        var project = projects.lastOrNull { file.startsWith(it.dir) }
        if (project == null) {
          if (rootProject == null) {
            val name = req.root.name.ifEmpty { "root" }
            rootProject =
              Project(req.root, req.repoPath(req.root), "project", if (projects.any { it.name == name }) "$name@." else name)
          }
          project = rootProject
        }
        if (set != null && OTHER_PLATFORMS.any { set.startsWith(it) }) {
          skipped.getOrPut(project.name) { sortedSetOf() }.add(set)
          continue
        }
        if (ext == "java") {
          java.add(file)
          continue
        }
        val test = (set != null && (set == "test" || set.endsWith("Test"))) || Glob.any(rootRel, tests)
        kotlin.add(SourceFile(file, req.repoPath(file), project, set, test))
      }
    }
    val all = (projects + listOfNotNull(rootProject)).sortedBy { it.rel }
    val sourcepath = ArrayList<Path>()
    for (dir in req.optionList("sourcepath")) {
      val d = req.root.resolve(dir).normalize()
      if (!d.isDirectory()) throw IllegalArgumentException("the sourcepath folder $dir names no folder")
      walk(d).filterTo(sourcepath) { it.extension == "kt" || it.extension == "java" }
    }
    return Layout(
      all.filter { p -> kotlin.any { it.project === p } },
      kotlin.sortedBy { it.rel }.distinctBy { it.rel },
      java.sorted().distinct(),
      sourcepath.sorted(),
      skipped,
    )
  }

  /** Reports whether the include and exclude globs keep a root-relative path. */
  private fun kept(rel: String, req: Request): Boolean {
    val paths = ancestors(rel)
    if (req.include.isNotEmpty() && paths.none { Glob.any(it, req.include) }) return false
    return paths.none { Glob.any(it, req.exclude) }
  }

  /** Lists a path and each folder above it, such as `a/b/c.kt`, `a/b` and `a`. */
  private fun ancestors(rel: String): List<String> {
    val out = ArrayList<String>()
    var p = rel
    while (p.isNotEmpty()) {
      out.add(p)
      p = p.substringBeforeLast('/', "")
    }
    return out
  }

  /** Lists the files under a folder, sorted, outside build and hidden folders. */
  private fun walk(start: Path): List<Path> {
    val out = ArrayList<Path>()
    Files.walk(start).use { stream ->
      stream.forEach { p ->
        if (p.isRegularFile() && start.relativize(p).none { it.name in SKIP || it.name.startsWith(".") }) {
          out.add(p.toAbsolutePath().normalize())
        }
      }
    }
    return out.sorted()
  }

  /** Finds every build file under the root; each folder with one makes a project. */
  private fun findProjects(req: Request): List<Project> {
    val out = ArrayList<Project>()
    Files.walk(req.root).use { stream ->
      stream
        .filter { it.isDirectory() && req.root.relativize(it).none { n -> n.name in SKIP || n.name.startsWith(".") } }
        .sorted()
        .forEach { dir ->
          val gradle = listOf("build.gradle.kts", "build.gradle").map(dir::resolve).firstOrNull { it.isRegularFile() }
          val pom = dir.resolve("pom.xml")
          when {
            gradle != null -> out.add(Project(dir, req.repoPath(dir), "Gradle project", gradleName(dir)))
            pom.isRegularFile() -> out.add(Project(dir, req.repoPath(dir), "Maven project", mavenName(pom, dir)))
          }
        }
    }
    // The deepest project comes last, so that lastOrNull finds the nearest one.
    return out.sortedBy { it.dir.nameCount }
  }

  /** Takes `rootProject.name` from a settings file beside a Gradle build, else the folder's name. */
  private fun gradleName(dir: Path): String {
    for (f in listOf("settings.gradle.kts", "settings.gradle")) {
      val p = dir.resolve(f)
      if (p.isRegularFile()) {
        val m = Regex("""rootProject\.name\s*=\s*["']([^"']+)["']""").find(p.readText())
        if (m != null) return m.groupValues[1]
      }
    }
    return dir.name
  }

  /** Takes the project's own `artifactId` from a `pom.xml`, else the folder's name. */
  private fun mavenName(pom: Path, dir: Path): String {
    val text = pom.readText().replace(Regex("(?s)<parent>.*?</parent>"), "").replace(Regex("(?s)<!--.*?-->"), "")
    val depth0 = text.replace(Regex("(?s)<(dependencies|build|profiles|dependencyManagement)>.*?</\\1>"), "")
    return Regex("<artifactId>\\s*([^<\\s]+)\\s*</artifactId>").find(depth0)?.groupValues?.get(1) ?: dir.name
  }

  /** Gives the second and later projects of one name a suffix with their path. */
  private fun unique(projects: List<Project>) {
    val seen = HashSet<String>()
    for (p in projects) {
      if (!seen.add(p.name)) p.name = "${p.name}@${p.rel}"
    }
  }
}
