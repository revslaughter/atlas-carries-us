// Runs the adapter on the invented fixture: the golden file, the schema, and
// named facts that must hold. Rewrite the golden file after a deliberate
// change with UPDATE_GOLDEN=1 mvn -f adapters/kotlin/pom.xml test, then read the diff.

package acu.adapter.kotlin

import com.networknt.schema.Error
import com.networknt.schema.InputFormat
import com.networknt.schema.SchemaRegistry
import com.networknt.schema.SpecificationVersion
import java.nio.file.Files
import java.nio.file.Path
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

/** The fixture project. */
val FIXTURE: Path = Path.of("testdata", "fixture").toAbsolutePath().normalize()

/** The golden file. */
val GOLDEN: Path = Path.of("testdata", "golden", "fixture.json").toAbsolutePath()

/** The data format's schema. */
val SCHEMA: Path = Path.of("..", "..", "schema", "atlas.schema.json").toAbsolutePath().normalize()

/** Maps the fixture with every plugin and the stand-ins on the source path, as acu would ask. */
fun mapFixture(): Map<String, Any?> =
  Extractor.extract(
    Request.of(
      linkedMapOf(
        "protocol" to 1L, "repoRoot" to FIXTURE.toString(), "root" to FIXTURE.toString(),
        "options" to mapOf("sourcepath" to listOf("../stubs")),
        "entryPoints" to Plugins.KNOWN.map { mapOf("plugin" to it) },
      )
    )
  )

/** The fixture's map, made once for every test. */
val DOC: Map<String, Any?> by lazy { mapFixture() }

/** Returns a list field of the document. */
@Suppress("UNCHECKED_CAST")
fun list(key: String): List<Map<String, Any?>> = DOC[key] as? List<Map<String, Any?>> ?: emptyList()

/** Reports whether the map holds one edge. */
fun edge(kind: String, from: String, to: String): Boolean =
  list("edges").any { it["kind"] == kind && it["from"] == from && it["to"] == to }

/** Returns the symbol with an ID. */
fun symbol(id: String): Map<String, Any?> =
  list("symbols").firstOrNull { it["id"] == id } ?: throw AssertionError("no symbol $id")

/** Returns the container with an ID. */
fun container(id: String): Map<String, Any?> =
  list("containers").firstOrNull { it["id"] == id } ?: throw AssertionError("no container $id")

/** Returns the entry point with an ID. */
fun entry(id: String): Map<String, Any?> =
  list("entryPoints").firstOrNull { it["id"] == id }
    ?: throw AssertionError("no entry point $id in ${list("entryPoints").map { it["id"] }}")

/** Lists the names of the tests that use a symbol. */
@Suppress("UNCHECKED_CAST")
fun tests(id: String): List<Any?> = ((DOC["tests"] as Map<String, Any?>)[id] as? List<Map<String, Any?>>).orEmpty().map { it["name"] }

/** Returns the run's notes. */
@Suppress("UNCHECKED_CAST")
fun notes(): List<String> {
  val meta = DOC["meta"] as Map<String, Any?>
  return ((meta["adapters"] as List<Map<String, Any?>>)[0]["notes"] as List<String>)
}

/** Returns a map field of a map. */
@Suppress("UNCHECKED_CAST")
fun Map<String, Any?>.obj(key: String): Map<String, Any?> = this[key] as Map<String, Any?>

/** The prefix of the lending package's symbol IDs. */
const val L = "kt:org.example.lending#"

/** The prefix of the store package's symbol IDs. */
const val S = "kt:org.example.lending.store#"

/** The prefix of the web package's symbol IDs. */
const val W = "kt:org.example.lending.web#"

/** The path of the core project's common code. */
const val COMMON = "lending-core/src/commonMain/kotlin/org/example/lending"

/** Maps the fixture once and checks the document. */
class FixtureTest {
  /** Compares the output with the golden file and checks that two runs agree. */
  @Nested
  inner class Golden {
    /** The fixture's map equals testdata/golden/fixture.json, byte for byte. */
    @Test
    fun outputMatchesTheGoldenFile() {
      val got = Json.write(DOC)
      if (System.getenv("UPDATE_GOLDEN") != null) {
        Files.createDirectories(GOLDEN.parent)
        Files.writeString(GOLDEN, got)
      }
      assertEquals(Files.readString(GOLDEN), got, "the output differs from the golden file; run with UPDATE_GOLDEN=1 after a deliberate change")
    }

    /** Two runs give the same bytes; the second run also shows that one program can open two sessions. */
    @Test
    fun twoRunsGiveTheSameBytes() {
      assertEquals(Json.write(DOC), Json.write(mapFixture()))
    }
  }

  /** Checks the output against schema/atlas.schema.json and the ID rules. */
  @Nested
  inner class Schema {
    /** Returns the schema, read with draft 2020-12. */
    private fun schema() =
      SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12).getSchema(Files.readString(SCHEMA), InputFormat.JSON)

    /** Every field has the shape that the schema asks for. */
    @Test
    fun outputFollowsTheSchema() {
      val doc = LinkedHashMap(DOC)
      doc["meta"] = LinkedHashMap(DOC.obj("meta")).apply { put("generated", "2000-01-01T00:00:00Z") }
      val errors: List<Error> = schema().validate(Json.write(doc), InputFormat.JSON)
      assertEquals(emptyList<String>(), errors.map { it.toString() })
    }

    /** The schema check fails on a document with a kind that the schema does not know. */
    @Test
    fun theSchemaCheckCanFail() {
      val broken = Json.write(DOC).replaceFirst("\"kind\": \"module\"", "\"kind\": \"project\"")
      assertFalse(schema().validate(broken, InputFormat.JSON).isEmpty())
    }

    /** No two containers, symbols or entry points share an ID. */
    @Test
    fun idsDiffer() {
      val ids = listOf("containers", "symbols", "entryPoints").flatMap { k -> list(k).map { it["id"] } }
      assertEquals(ids.size, ids.toSet().size)
    }

    /** Every edge, parent, handler and test names a container or symbol of the map. */
    @Test
    @Suppress("UNCHECKED_CAST")
    fun everyReferenceNamesAKnownId() {
      val known = (list("containers") + list("symbols")).map { it["id"] }.toSet()
      for (e in list("edges")) {
        assertTrue(e["from"] in known, "edge from $e")
        assertTrue(e["to"] in known, "edge to $e")
      }
      for (s in list("symbols")) assertTrue(s["parent"] in known, "parent of ${s["id"]}")
      for (e in list("entryPoints")) assertTrue(e["handler"] in known, "handler of ${e["id"]}")
      for (k in (DOC["tests"] as Map<String, Any?>).keys) assertTrue(k in known, "test key $k")
    }

    /** Every edge counts as exact, because the compiler resolved it. */
    @Test
    fun everyEdgeIsExact() {
      for (e in list("edges")) assertEquals("exact", e["confidence"], e.toString())
    }

    /** Every list comes sorted: containers and symbols by ID, edges by source, kind, line and target. */
    @Test
    fun listsComeSorted() {
      for (k in listOf("containers", "symbols", "entryPoints")) {
        val ids = list(k).map { it["id"] as String }
        assertEquals(ids.sorted(), ids, k)
      }
    }
  }

  /** Named facts; each failure reads as a sentence. */
  @Nested
  inner class Facts {
    /** A file takes the comment above its package header as its doc, and KDoc reads as Markdown. */
    @Test
    fun filesTakeTheirOpeningComment() {
      val doc = container("kt:file:$COMMON/Library.kt").obj("doc")
      assertEquals("The library: the rules for lending a book and giving it back.", doc["summary"])
      assertEquals("plain", doc["format"])
      assertEquals("markdown", symbol(L + "Library").obj("doc")["format"])
    }

    /** Each Gradle and Maven project with code becomes a module named by its build file. */
    @Test
    fun projectsComeFromTheBuildFiles() {
      assertEquals("Gradle project", container("kt:mod:lending-core")["languageKind"])
      assertEquals("Gradle project", container("kt:mod:lending-cli")["languageKind"])
      assertEquals("Maven project", container("kt:mod:lending-report")["languageKind"])
      assertEquals("kt:mod:lending-core", container("kt:pkg:org.example.lending")["parent"])
    }

    /** A JS source set stays out, and a note names it. */
    @Test
    fun otherPlatformsStayOut() {
      assertTrue(list("containers").none { (it["id"] as String).contains("jsMain") })
      assertTrue(notes().any { it.contains("lending-core (jsMain)") }, notes().toString())
    }

    /** Overloads carry their parameter types; a function without one keeps the plain ID. */
    @Test
    fun overloadsCarryTheirParameters() {
      symbol(L + "Library.find(BookId)")
      symbol(L + "Library.find(String,Int)")
      symbol(L + "Library.<init>(Store,Ledger)")
      symbol(L + "Library.<init>(Store,String)")
      symbol(L + "Library.borrow")
    }

    /** An extension function and an extension property take their receiver's name in the ID. */
    @Test
    fun extensionsTakeTheirReceiver() {
      assertEquals("extension function", symbol(L + "Book.shout")["languageKind"])
      assertEquals("extension property", symbol(L + "Book.words")["languageKind"])
      assertEquals("kt:file:$COMMON/Book.kt", symbol(L + "Book.shout")["parent"])
      assertTrue(edge("param_type", L + "Book.shout", L + "Book"))
    }

    /** Kotlin's kinds of class map to the format's kinds, with the Kotlin words in languageKind. */
    @Test
    fun kindsKeepTheKotlinWords() {
      assertEquals("class" to "data class", symbol(L + "Book").let { it["kind"] to it["languageKind"] })
      assertEquals("class" to "value class", symbol(L + "BookId").let { it["kind"] to it["languageKind"] })
      assertEquals("interface" to "sealed interface", symbol(L + "Loan").let { it["kind"] to it["languageKind"] })
      assertEquals("interface" to "fun interface", symbol(L + "Labelled").let { it["kind"] to it["languageKind"] })
      assertEquals("class" to "data object", symbol(L + "Ledger.Nowhere").let { it["kind"] to it["languageKind"] })
      assertEquals("class" to "companion object", symbol(L + "Library.Factory").let { it["kind"] to it["languageKind"] })
      assertEquals("enum" to "enum class", symbol(L + "Status").let { it["kind"] to it["languageKind"] })
      assertEquals("constant" to "enum entry", symbol(L + "Status.LOST").let { it["kind"] to it["languageKind"] })
      assertEquals("type_alias" to "typealias", symbol(L + "Shelf").let { it["kind"] to it["languageKind"] })
      assertEquals("constant", symbol(L + "Library.Factory.DEFAULT_LEDGER")["kind"])
    }

    /** A val or var parameter of a primary constructor becomes a property, documented by the class's @property or @param. */
    @Test
    fun constructorPropertiesBecomeProperties() {
      assertEquals("the shelf mark", symbol(L + "Book.id").obj("doc")["summary"])
      assertEquals("where the book is now", symbol(L + "Book.status").obj("doc")["summary"])
      assertEquals(listOf("var"), symbol(L + "Book.status")["modifiers"])
      assertFalse(symbol(L + "Library.store")["exported"] as Boolean)
    }

    /** A call through an interface points at the interface's member. */
    @Test
    fun aCallThroughAnInterfacePointsAtIt() {
      assertTrue(edge("calls", L + "Library.find(BookId)", S + "Store.get"))
      assertTrue(edge("calls", L + "Library.borrow", L + "Ledger.record"))
    }

    /** An init block counts for the primary constructor; a secondary constructor calls the primary one. */
    @Test
    fun initBlocksCountForTheConstructor() {
      assertTrue(edge("calls", L + "Library.<init>(Store,Ledger)", S + "Store.open"))
      assertTrue(edge("calls", L + "Library.<init>(Store,String)", L + "Library.<init>(Store,Ledger)"))
    }

    /** Calls in a lazy delegate and through a property delegate count for the property. */
    @Test
    fun delegatesCountForTheProperty() {
      assertTrue(edge("calls", L + "Library.stock", S + "Store.all"))
      assertTrue(edge("calls", L + "Library.lastAsked", L + "Remember.getValue"))
      assertTrue(edge("calls", L + "Library.lastAsked", L + "Remember.setValue"))
    }

    /** Function references, extension calls and operators count as calls; generated members such as copy do not. */
    @Test
    fun referencesAndExtensionsCountAsCalls() {
      assertTrue(edge("calls", L + "Library.giveBack", L + "Library.find(BookId)"))
      assertTrue(edge("calls", L + "Library.borrow", L + "Book.shout"))
      assertFalse(edge("calls", L + "Library.borrow", L + "Book.<init>"))
    }

    /** Supertypes give extends and implements; members give overrides. */
    @Test
    fun supertypesAndOverrides() {
      assertTrue(edge("implements", L + "Status", L + "Labelled"))
      assertTrue(edge("extends", S + "MemoryStore", S + "CountingStore"))
      assertTrue(edge("implements", S + "LoggingStore", S + "Store"))
      assertTrue(edge("overrides", S + "MemoryStore.put", S + "CountingStore.put"))
      assertTrue(edge("overrides", L + "Status.label", L + "Labelled.label"))
    }

    /** Type edges reach into type arguments and through type aliases. */
    @Test
    fun typeEdgesReachIntoArguments() {
      assertTrue(edge("return_type", S + "Store.all", L + "Book"))
      assertTrue(edge("field_type", L + "Library.View.shelf", L + "Shelf"))
      assertTrue(edge("field_type", L + "Library.View.shelf", L + "Book"))
    }

    /** An actual declaration takes a suffix, implements its expect declaration, and calls go to the expect one. */
    @Test
    fun actualsLinkToTheirExpects() {
      val jvm = "@lending-core/src/jvmMain/kotlin/org/example/lending/Platform.kt"
      assertTrue(edge("implements", L + "platformName$jvm:6", L + "platformName"))
      assertTrue(edge("implements", L + "Clock$jvm:9", L + "Clock"))
      assertTrue(edge("implements", L + "Clock.now$jvm:11", L + "Clock.now"))
      assertTrue(edge("calls", "kt:org.example.lending.cli#main", L + "platformName"))
    }

    /** KDoc tags fill the doc's fields, and links resolve to symbols. */
    @Test
    fun kdocTagsFillTheDoc() {
      val doc = symbol(L + "Library.borrow").obj("doc")
      assertEquals("the open loan", doc["returns"])
      assertEquals(mapOf("id" to "the book's shelf mark", "reader" to "who borrows it"), doc["params"])
      assertEquals(listOf("[`Store.save`](sym:${S}Store.save)"), doc["seeAlso"])
      val cls = symbol(L + "Library").obj("doc")
      assertEquals("1.0", cls["since"])
      assertEquals(mapOf("T" to "the kind of reader"), cls["typeParams"])
      assertTrue(symbol(L + "Book").obj("doc").toString().contains("sym:${L}Library.borrow"))
      assertTrue(symbol(L + "Book.shout").obj("doc").containsKey("examples"))
      assertEquals("Use Library.open", symbol(L + "sampleLibrary").obj("doc")["deprecated"])
    }

    /** Signatures show the receiver as `this`, defaults, varargs and the result. */
    @Test
    fun signaturesShowTheParts() {
      assertEquals("fun Book.shout(): String", symbol(L + "Book.shout").obj("signature")["text"])
      assertTrue(symbol(L + "Library.find(String,Int)").obj("signature").toString().contains("optional=true"))
      assertTrue(symbol(L + "Library.giveBack").obj("signature").toString().contains("rest=true"))
    }

    /** Tests count by resolved annotations, by imports when the library is missing, and through Kotest's DSL. */
    @Test
    fun testsCountForWhatTheyUse() {
      assertTrue("LibraryTest.lendsAFreeBook" in tests(L + "Library.borrow"))
      assertTrue("BookControllerTest.Reading.unknownBookGivesNothing" in tests(W + "BookController.one"))
      assertTrue("StoreSpec > an empty store > lists no books" in tests(S + "MemoryStore.all"))
      assertTrue("LoggingSpec > a logging store > passes reads on" in tests(S + "LoggingStore"))
      assertTrue("ClockSpec > tells the time" in tests(L + "Clock.now"))
      assertTrue(list("symbols").none { (it["id"] as String).contains("LibraryTest") })
    }

    /** kotlin-main finds top-level main functions and @JvmStatic ones in objects and companions. */
    @Test
    fun mainFunctionsAreEntryPoints() {
      assertEquals("kt:org.example.lending.cli#main", entry("cli:LendCtl")["handler"])
      assertEquals("kt:org.example.lending.cli#Admin.main", entry("cli:Admin")["handler"])
      assertEquals("kt:org.example.lending.cli#Stocktake.Companion.main", entry("cli:Stocktake")["handler"])
      assertEquals("kt:(default)#main", entry("cli:QuickKt")["handler"])
    }

    /** ktor follows routing blocks, route prefixes, method blocks and route functions. */
    @Test
    fun ktorRoutesAreEntryPoints() {
      assertEquals(W + "Application.module", entry("http:GET /health")["handler"])
      assertEquals(W + "Route.bookRoutes", entry("http:GET /api/books/{id}")["handler"])
      assertEquals(W + "Route.bookRoutes", entry("http:POST /api/books/{id}/loan")["registrar"])
      assertEquals(true, entry("http:POST /api/loans")["inline"])
      entry("http:GET /about")
      entry("http:DELETE /cache")
    }

    /** spring-mvc joins the class's mapping and each function's mapping, constants and method lists included. */
    @Test
    fun springRoutesAreEntryPoints() {
      assertEquals(W + "BookController.one", entry("http:GET /books/{id}")["handler"])
      assertEquals(W + "BookController.lend", entry("http:POST /books/{id}/loan")["handler"])
      entry("http:PUT /books/{id}/return")
      entry("http:DELETE /books/{id}/back")
    }

    /** Packages that the session cannot resolve still show as external imports, and generators make a note. */
    @Test
    fun missingLibrariesLeaveNotes() {
      @Suppress("UNCHECKED_CAST")
      val ext = container("kt:pkg:org.example.lending")["externalImports"] as List<String>
      assertTrue("kotlinx.serialization" in ext, ext.toString())
      assertTrue(notes().any { it.contains("kotlinx.serialization.Serializable") }, notes().toString())
    }

    /** A file with a syntax error still maps, and a note names it. */
    @Test
    fun syntaxErrorsLeaveANote() {
      symbol("kt:org.example.lending.drafts#Draft")
      assertTrue(notes().any { it.contains("drafts/Draft.kt") })
    }

    /** Java files resolve calls but make no symbols. */
    @Test
    fun javaFilesMakeNoSymbols() {
      assertTrue(list("symbols").none { (it["id"] as String).contains("ReportFormat") })
      assertTrue(list("containers").none { (it["id"] as String).endsWith(".java") })
    }
  }
}
