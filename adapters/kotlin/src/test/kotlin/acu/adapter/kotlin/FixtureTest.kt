// Runs the adapter on each fixture folder under testdata/: the request of
// its request.json, one golden file, and schema validation. A new folder
// joins without a change here. Rewrite the golden files after a deliberate
// change with UPDATE_GOLDEN=1 mvn -f adapters/kotlin/pom.xml verify, then
// read the diff.

package acu.adapter.kotlin

import com.networknt.schema.InputFormat
import com.networknt.schema.SchemaRegistry
import com.networknt.schema.SpecificationVersion
import java.nio.file.Files
import java.nio.file.Path
import kotlin.io.path.isDirectory
import kotlin.io.path.listDirectoryEntries
import kotlin.io.path.name
import kotlin.io.path.nameWithoutExtension
import kotlin.io.path.readText
import kotlin.io.path.writeText
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.TestFactory

/** The folder that holds the fixtures and their golden files. */
private val TESTDATA: Path = Path.of("testdata").toAbsolutePath()

/** The folder that holds one golden file for each fixture. */
private val GOLDEN: Path = TESTDATA.resolve("golden")

/** The names of the fixtures, sorted. */
private val FIXTURES: List<String> =
  TESTDATA.listDirectoryEntries().filter { it.isDirectory() && it.name != "golden" }.map { it.name }.sorted()

/** The data format's schema, ready to validate. */
private val SCHEMA =
  SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12)
    .getSchema(Path.of("..", "..", "schema", "atlas.schema.json").readText(), InputFormat.JSON)

/** Maps one fixture as `acu` would ask, with an empty time, as its golden file holds it. */
private fun map(fixture: String): Map<String, Any?> {
  val dir = TESTDATA.resolve(fixture)
  @Suppress("UNCHECKED_CAST")
  val request = LinkedHashMap(Json.parse(dir.resolve("request.json").readText()) as Map<String, Any?>)
  request["root"] = dir.toString()
  request["repoRoot"] = dir.toString()
  return Extractor.extract(Request.of(request), "")
}

/** Returns what the schema finds wrong in a document, after it fills the empty time. */
private fun errors(json: String): List<String> =
  SCHEMA.validate(json.replace("\"generated\": \"\"", "\"generated\": \"2000-01-01T00:00:00Z\""), InputFormat.JSON)
    .map { it.toString() }

/** Checks every fixture. */
class FixtureTest {
  /** Each fixture's map equals its golden file byte for byte, and two runs agree. */
  @TestFactory
  fun outputMatchesTheGoldenFile(): List<DynamicTest> =
    FIXTURES.map { fixture ->
      DynamicTest.dynamicTest(fixture) {
        val got = Json.write(map(fixture))
        val golden = GOLDEN.resolve("$fixture.json")
        if (System.getenv("UPDATE_GOLDEN") != null) {
          Files.createDirectories(GOLDEN)
          golden.writeText(got)
        }
        assertEquals(golden.readText(), got, "run with UPDATE_GOLDEN=1 after a deliberate change")
        assertEquals(got, Json.write(map(fixture)), "two runs give different bytes")
      }
    }

  /** Each fixture's map follows schema/atlas.schema.json. */
  @TestFactory
  fun outputFollowsTheSchema(): List<DynamicTest> =
    FIXTURES.map { fixture ->
      DynamicTest.dynamicTest(fixture) { assertEquals(emptyList<String>(), errors(Json.write(map(fixture)))) }
    }

  /** The schema check fails on a document with a wrong version, so that it can fail at all. */
  @Test
  fun theSchemaCheckCanFail() {
    val broken = Json.write(map(FIXTURES.first())).replaceFirst("\"version\": 1", "\"version\": 2")
    assertFalse(errors(broken).isEmpty())
  }

  /** Each golden file has a fixture folder, and there is at least one. */
  @Test
  fun goldenFilesAndFixturesPairUp() {
    assertFalse(FIXTURES.isEmpty(), "testdata holds no fixture folder")
    assertEquals(FIXTURES, GOLDEN.listDirectoryEntries("*.json").map { it.nameWithoutExtension }.sorted())
  }
}
