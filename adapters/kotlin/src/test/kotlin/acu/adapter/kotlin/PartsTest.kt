// Unit tests of the adapter's small parts: globs, JSON, KDoc, Markdown, the
// request, the plugin check and route paths.

package acu.adapter.kotlin

import java.nio.file.Files
import java.nio.file.Path
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir

/** Tests the parts that need no session. */
class PartsTest {
  /** Globs match folders with `**` and names with `*`. */
  @Test
  fun globsMatchWholePaths() {
    assertTrue(Glob.any("a/src/test/kotlin/X.kt", listOf("**/src/test/**")))
    assertTrue(Glob.any("a/src/jvmTest/kotlin/X.kt", listOf("**/src/*Test/**")))
    assertTrue(Glob.any("LibraryTest.kt", listOf("**/*Test.kt")))
    assertFalse(Glob.any("src/x/Y.kt", listOf("src/*.kt")))
  }

  /** JSON reads back what it writes. */
  @Test
  fun jsonReadsWhatItWrites() {
    val m = linkedMapOf<String, Any?>("text" to "a \"quoted\"\nline\u0001", "list" to listOf(1L, true, "é"), "empty" to emptyMap<String, Any?>())
    assertEquals(m, Json.parse(Json.write(m)))
    assertEquals("{\n  \"a\": []\n}\n", Json.write(mapOf("a" to emptyList<Any?>())))
  }

  /** KDoc splits into its body and its tags, with a subject for the tags that take one. */
  @Test
  fun kdocSplitsIntoBodyAndTags() {
    val k = KDocText.of("/**\n * Lends a book.\n *\n * More text.\n * @param id the mark\n *   on the spine\n * @return the loan\n */")
    assertEquals("Lends a book.\n\nMore text.", k.body)
    assertEquals(listOf(Triple("param", "id", "the mark\non the spine"), Triple("return", "", "the loan")), k.tags)
  }

  /** A KDoc link becomes a Markdown link to the symbol, or code when it names nothing in the map. */
  @Test
  fun kdocLinksBecomeSymbolLinks() {
    val md = Markdown { if (it == "Store.save") "kt:p#Store.save" else null }
    assertEquals("See [`Store.save`](sym:kt:p#Store.save) and `Other`.", md.inline("See [Store.save] and [Other]."))
    assertEquals("Read [the rule](sym:kt:p#Store.save).", md.inline("Read [the rule][Store.save]."))
  }

  /** The summary is the first sentence; a licence header does not count as a file's doc. */
  @Test
  fun summariesTakeTheFirstSentence() {
    assertEquals("Lends a book.", Docs.firstSentence("Lends a book. Then it records the loan."))
    assertTrue(Docs.isLicence("Copyright (C) 2020 Square, Inc.\n\nLicensed under the Apache License, Version 2.0"))
  }

  /** A request needs protocol 1. */
  @Test
  fun requestsNeedProtocolOne(@TempDir dir: Path) {
    val req = mapOf("protocol" to 2L, "root" to dir.toString(), "repoRoot" to dir.toString())
    assertThrows(IllegalArgumentException::class.java) { Request.of(req) }
  }

  /** An unknown plugin fails with a message that names the known ones. */
  @Test
  fun unknownPluginsFail() {
    val e = assertThrows(IllegalArgumentException::class.java) { Plugins.check(listOf("express")) }
    assertTrue(e.message!!.contains("kotlin-main, ktor, spring-mvc"), e.message)
  }

  /** Route paths join with one slash between parts. */
  @Test
  fun routePathsJoin() {
    assertEquals("/api/books/{id}", Plugins.join("/api/", "/books/{id}"))
    assertEquals("/", Plugins.join("", ""))
    assertEquals("/books", Plugins.join("books", ""))
  }

  /** Projects take their names from settings.gradle.kts, pom.xml or the folder, and build folders stay out. */
  @Test
  fun projectsTakeTheirNames(@TempDir dir: Path) {
    Files.writeString(dir.resolve("settings.gradle.kts"), "rootProject.name = \"shelf\"\n")
    Files.writeString(dir.resolve("build.gradle.kts"), "\n")
    val src = Files.createDirectories(dir.resolve("src/main/kotlin/p"))
    Files.writeString(src.resolve("A.kt"), "package p\nclass A\n")
    val built = Files.createDirectories(dir.resolve("build/generated/p"))
    Files.writeString(built.resolve("B.kt"), "package p\nclass B\n")
    val m = Files.createDirectories(dir.resolve("m/src/main/kotlin"))
    Files.writeString(dir.resolve("m/pom.xml"), "<project><parent><artifactId>x</artifactId></parent><artifactId>maven-one</artifactId></project>")
    Files.writeString(m.resolve("C.kt"), "class C\n")
    val req = Request.of(mapOf("protocol" to 1L, "root" to dir.toString(), "repoRoot" to dir.toString()))
    val layout = Projects.find(req)
    assertEquals(listOf("m/src/main/kotlin/C.kt", "src/main/kotlin/p/A.kt"), layout.kotlin.map { it.rel })
    assertEquals(listOf("maven-one", "shelf"), layout.kotlin.map { it.project.name })
  }
}
