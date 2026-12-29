// Opens one standalone session of the Kotlin Analysis API over a run's
// files: the only file that knows how the session is built, so that a move
// of the Kotlin version touches one place (docs/plans/phase-6-kotlin.md).

package acu.adapter.kotlin

import com.intellij.openapi.Disposable
import com.intellij.openapi.util.Disposer
import java.nio.file.Path
import org.jetbrains.kotlin.analysis.api.projectStructure.KaSourceModule
import org.jetbrains.kotlin.analysis.api.standalone.buildStandaloneAnalysisAPISession
import org.jetbrains.kotlin.analysis.project.structure.builder.buildKtLibraryModule
import org.jetbrains.kotlin.analysis.project.structure.builder.buildKtSdkModule
import org.jetbrains.kotlin.analysis.project.structure.builder.buildKtSourceModule
import org.jetbrains.kotlin.platform.jvm.JvmPlatforms
import org.jetbrains.kotlin.psi.KtFile

/**
 * One analysis session: the run's Kotlin files as syntax trees that the
 * session resolves on request.
 *
 * @property files the Kotlin files of the map, by absolute path
 */
class Session private constructor(private val disposable: Disposable, val files: Map<Path, KtFile>) :
  AutoCloseable {
  /** Frees the session's caches; the trees must not serve after this. */
  override fun close() = Disposer.dispose(disposable)

  /** Opens sessions. */
  companion object {
    /** The Kotlin standard library that the adapter itself runs with, which also serves the code under analysis. */
    private val stdlib: Path = Path.of(KotlinVersion::class.java.protectionDomain.codeSource.location.toURI())

    /**
     * Opens a session over the layout's files.
     *
     * @param classpath jars and class folders of the project's dependencies
     * @param jdkHome the JDK whose classes the code sees
     */
    fun open(layout: Layout, classpath: List<Path>, jdkHome: Path): Session {
      val disposable = Disposer.newDisposable("acu-adapter-kotlin")
      val platform = JvmPlatforms.defaultJvmPlatform
      lateinit var main: KaSourceModule
      val api =
        buildStandaloneAnalysisAPISession(projectDisposable = disposable) {
          buildKtModuleProvider {
            this.platform = platform
            val jdk = buildKtSdkModule {
              this.platform = platform
              addBinaryRootsFromJdkHome(jdkHome, isJre = false)
              libraryName = "jdk"
            }
            val libs = buildKtLibraryModule {
              this.platform = platform
              addBinaryRoot(stdlib)
              addBinaryRoots(classpath)
              libraryName = "classpath"
            }
            val sourcepath =
              if (layout.sourcepath.isEmpty()) null
              else
                addModule(
                  buildKtSourceModule {
                    this.platform = platform
                    moduleName = "sourcepath"
                    layout.sourcepath.forEach(::addSourceRoot)
                    addRegularDependency(jdk)
                    addRegularDependency(libs)
                  }
                )
            main =
              addModule(
                buildKtSourceModule {
                  this.platform = platform
                  moduleName = "main"
                  layout.kotlin.forEach { addSourceRoot(it.abs) }
                  layout.java.forEach(::addSourceRoot)
                  sourcepath?.let(::addRegularDependency)
                  addRegularDependency(jdk)
                  addRegularDependency(libs)
                }
              )
          }
        }
      val files = HashMap<Path, KtFile>()
      for (f in api.modulesWithFiles[main].orEmpty()) {
        if (f is KtFile) files[Path.of(f.virtualFile.path).toAbsolutePath().normalize()] = f
      }
      return Session(disposable, files)
    }
  }
}
