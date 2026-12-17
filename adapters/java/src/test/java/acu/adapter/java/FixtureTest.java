// Runs the adapter on the invented fixture: the golden file, the schema, and
// named facts that must hold. Rewrite the golden file after a deliberate
// change with UPDATE_GOLDEN=1 mvn -f adapters/java/pom.xml test, then read the diff.

package acu.adapter.java;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.networknt.schema.Error;
import com.networknt.schema.InputFormat;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/** Maps the fixture once and checks the document. */
class FixtureTest {
    /** The fixture project. */
    static final Path FIXTURE = Path.of("testdata", "fixture").toAbsolutePath().normalize();

    /** The golden file. */
    static final Path GOLDEN = Path.of("testdata", "golden", "fixture.json").toAbsolutePath();

    /** The data format's schema. */
    static final Path SCHEMA = Path.of("..", "..", "schema", "atlas.schema.json").toAbsolutePath().normalize();

    /** The fixture's map. */
    static final Map<String, Object> DOC = map();

    /** Maps the fixture with every plugin and the Spring stand-ins on the source path, as acu would ask. */
    static Map<String, Object> map() {
        Map<String, Object> req = new LinkedHashMap<>();
        req.put("protocol", 1L);
        req.put("repoRoot", FIXTURE.toString());
        req.put("root", FIXTURE.toString());
        req.put("options", Map.of("sourcepath", List.of("../stubs")));
        List<Object> eps = new ArrayList<>();
        for (String p : Plugins.KNOWN) {
            eps.add(Map.of("plugin", p));
        }
        req.put("entryPoints", eps);
        try {
            return Extractor.extract(Request.of(req));
        } catch (IOException e) {
            throw new AssertionError(e);
        }
    }

    /** Returns a list field of the document. */
    @SuppressWarnings("unchecked")
    static List<Map<String, Object>> list(String key) {
        return (List<Map<String, Object>>) DOC.getOrDefault(key, List.of());
    }

    /** Compares the output with the golden file and checks that two runs agree. */
    @Nested
    class Golden {
        /** The fixture's map equals testdata/golden/fixture.json, byte for byte. */
        @Test
        void outputMatchesTheGoldenFile() throws IOException {
            String got = Json.write(DOC);
            if (System.getenv("UPDATE_GOLDEN") != null) {
                Files.createDirectories(GOLDEN.getParent());
                Files.writeString(GOLDEN, got, StandardCharsets.UTF_8);
            }
            String want = Files.readString(GOLDEN, StandardCharsets.UTF_8);
            assertEquals(want, got, "the output differs from the golden file; run with UPDATE_GOLDEN=1 after a deliberate change");
        }

        /** Two runs give the same bytes. */
        @Test
        void twoRunsGiveTheSameBytes() {
            assertEquals(Json.write(DOC), Json.write(map()));
        }
    }

    /** Checks the output against schema/atlas.schema.json and the ID rules. */
    @Nested
    class Schema {
        /** Every field has the shape that the schema asks for. */
        @Test
        @SuppressWarnings("unchecked")
        void outputFollowsTheSchema() throws IOException {
            Map<String, Object> doc = new LinkedHashMap<>(DOC);
            Map<String, Object> meta = new LinkedHashMap<>((Map<String, Object>) doc.get("meta"));
            meta.put("generated", "2000-01-01T00:00:00Z");
            doc.put("meta", meta);
            var schema = SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12)
                    .getSchema(Files.readString(SCHEMA, StandardCharsets.UTF_8), InputFormat.JSON);
            List<Error> errors = schema.validate(Json.write(doc), InputFormat.JSON);
            assertEquals(List.of(), errors.stream().map(Error::toString).toList());
        }

        /** The schema check fails on a document with a kind that the schema does not know. */
        @Test
        void theSchemaCheckCanFail() throws IOException {
            var schema = SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12)
                    .getSchema(Files.readString(SCHEMA, StandardCharsets.UTF_8), InputFormat.JSON);
            String broken = Json.write(DOC).replaceFirst("\"kind\": \"module\"", "\"kind\": \"project\"");
            assertFalse(schema.validate(broken, InputFormat.JSON).isEmpty());
        }

        /** No two containers, symbols or entry points share an ID. */
        @Test
        void idsDiffer() {
            List<Object> ids = new ArrayList<>();
            for (String k : List.of("containers", "symbols", "entryPoints")) {
                for (Map<String, Object> m : list(k)) {
                    ids.add(m.get("id"));
                }
            }
            assertEquals(ids.size(), new HashSet<>(ids).size());
        }

        /** Every edge, parent, handler and test names a container or symbol of the map. */
        @Test
        @SuppressWarnings("unchecked")
        void everyReferenceNamesAKnownId() {
            Set<Object> known = new HashSet<>();
            list("containers").forEach(c -> known.add(c.get("id")));
            list("symbols").forEach(s -> known.add(s.get("id")));
            for (Map<String, Object> e : list("edges")) {
                assertTrue(known.contains(e.get("from")), "edge from " + e);
                assertTrue(known.contains(e.get("to")), "edge to " + e);
            }
            for (Map<String, Object> s : list("symbols")) {
                assertTrue(known.contains(s.get("parent")), "parent of " + s.get("id"));
            }
            for (Map<String, Object> e : list("entryPoints")) {
                assertTrue(known.contains(e.get("handler")), "handler of " + e.get("id"));
            }
            for (String k : ((Map<String, Object>) DOC.get("tests")).keySet()) {
                assertTrue(known.contains(k), "test key " + k);
            }
        }

        /** Every edge counts as exact, because javac resolved it. */
        @Test
        void everyEdgeIsExact() {
            for (Map<String, Object> e : list("edges")) {
                assertEquals("exact", e.get("confidence"), e.toString());
            }
        }
    }

    /** Reports whether the map holds one edge. */
    static boolean edge(String kind, String from, String to) {
        for (Map<String, Object> e : list("edges")) {
            if (e.get("kind").equals(kind) && e.get("from").equals(from) && e.get("to").equals(to)) {
                return true;
            }
        }
        return false;
    }

    /** Returns the symbol with an ID. */
    static Map<String, Object> symbol(String id) {
        for (Map<String, Object> s : list("symbols")) {
            if (s.get("id").equals(id)) {
                return s;
            }
        }
        throw new AssertionError("no symbol " + id);
    }

    /** Returns the container with an ID. */
    static Map<String, Object> container(String id) {
        for (Map<String, Object> c : list("containers")) {
            if (c.get("id").equals(id)) {
                return c;
            }
        }
        throw new AssertionError("no container " + id);
    }

    /** Returns the entry point with an ID. */
    static Map<String, Object> entry(String id) {
        for (Map<String, Object> e : list("entryPoints")) {
            if (e.get("id").equals(id)) {
                return e;
            }
        }
        throw new AssertionError("no entry point " + id + " in " + list("entryPoints").stream().map(e -> e.get("id")).toList());
    }

    /** Lists the names of the tests that use a symbol. */
    @SuppressWarnings("unchecked")
    static List<Object> tests(String id) {
        Map<String, Object> t = (Map<String, Object>) DOC.get("tests");
        List<Map<String, Object>> uses = (List<Map<String, Object>>) t.getOrDefault(id, List.of());
        return uses.stream().map(u -> u.get("name")).toList();
    }

    /** Returns the run's notes. */
    @SuppressWarnings("unchecked")
    static List<String> notes() {
        Map<String, Object> meta = (Map<String, Object>) DOC.get("meta");
        List<Map<String, Object>> adapters = (List<Map<String, Object>>) meta.get("adapters");
        return (List<String>) adapters.get(0).get("notes");
    }

    /** The prefix of the lending package's symbol IDs. */
    static final String L = "java:org.example.lending#";

    /** Named facts; each failure reads as a sentence. */
    @Nested
    class Facts {
        /** A file takes the comment above its package clause as its doc. */
        @Test
        @SuppressWarnings("unchecked")
        void filesTakeTheirOpeningComment() {
            Map<String, Object> doc = (Map<String, Object>) container(
                    "java:file:lending-core/src/main/java/org/example/lending/Library.java").get("doc");
            assertEquals("The library: the rules for lending books.", doc.get("summary"));
            assertEquals("plain", doc.get("format"));
            Map<String, Object> quick = (Map<String, Object>) container("java:file:lending-cli/src/main/java/Quick.java").get("doc");
            assertTrue(quick.get("summary").toString().startsWith("A compact source file"), quick.toString());
        }

        /** Each Maven and Gradle project with code becomes a module, and the pom.xml names it. */
        @Test
        void projectsComeFromTheBuildFiles() {
            assertEquals("Maven project", container("java:mod:lending-core").get("languageKind"));
            assertEquals("Gradle project", container("java:mod:lending-web").get("languageKind"));
            assertTrue(list("containers").stream().noneMatch(c -> c.get("id").equals("java:mod:lending-parent")),
                    "the parent without code makes no module");
        }

        /** A folder that build.gradle names outside its project belongs to that project. */
        @Test
        void aGradleSourceFolderJoinsItsProject() {
            assertEquals("java:mod:lending-web", container("java:pkg:org.example.lending.web").get("parent"));
            symbol("java:org.example.lending.web#Routes.BOOKS");
        }

        /** Overloads carry their erased parameter types; a method without one keeps the plain ID. */
        @Test
        void overloadsCarryTheirParameters() {
            symbol(L + "Library.find(BookId)");
            symbol(L + "Library.find(String,int)");
            symbol(L + "Library.<init>(Store)");
            symbol(L + "Library.borrow");
        }

        /** A call through an interface points at the interface method. */
        @Test
        void aCallThroughAnInterfacePointsAtIt() {
            assertTrue(edge("calls", L + "Library.find(BookId)", "java:org.example.lending.store#Store.find"));
        }

        /** An instance initializer counts for each constructor that does not start with this(…). */
        @Test
        void initializersCountForTheConstructors() {
            assertTrue(edge("calls", L + "Library.<init>(Store)", L + "Ledger.open"));
            assertFalse(edge("calls", L + "Library.<init>()", L + "Ledger.open"));
            assertTrue(edge("calls", L + "Library.<init>()", L + "Library.<init>(Store)"));
        }

        /** A static initializer makes no call edge. */
        @Test
        void aStaticInitializerMakesNoCall() {
            assertTrue(list("edges").stream().noneMatch(e -> e.get("to").equals(L + "Ledger.version")));
        }

        /** Calls in an anonymous class count for the member around it. */
        @Test
        void anonymousClassesCountForTheirMember() {
            assertTrue(edge("calls", L + "Library.giveBack", L + "Ledger.open"));
        }

        /** Method references count as calls. */
        @Test
        void methodReferencesCountAsCalls() {
            assertTrue(edge("calls", L + "Library.labels", L + "Labelled.label"));
        }

        /** Supertypes give extends and implements; methods give overrides. */
        @Test
        void supertypesAndOverrides() {
            assertTrue(edge("implements", L + "Status", L + "Labelled"));
            assertTrue(edge("extends", "java:org.example.lending.store#MemoryStore", "java:org.example.lending.store#AbstractStore"));
            assertTrue(edge("overrides", "java:org.example.lending.store#MemoryStore.save", "java:org.example.lending.store#Store.save"));
            assertTrue(edge("overrides", L + "Status.label", L + "Labelled.label"));
        }

        /** Type edges reach into generic type arguments. */
        @Test
        void typeEdgesReachIntoGenerics() {
            assertTrue(edge("field_type", L + "Library.store", L + "Book"));
            assertTrue(edge("return_type", L + "Library.find(BookId)", L + "Book"));
        }

        /** Packages import each other through the types they name. */
        @Test
        void packagesImportEachOther() {
            assertTrue(edge("imports", "java:pkg:org.example.lending.web", "java:pkg:org.example.lending"));
            assertTrue(edge("imports", "java:pkg:org.example.lending", "java:pkg:org.example.lending.store"));
        }

        /** Outside imports name their packages; the JDK's stay out. */
        @Test
        @SuppressWarnings("unchecked")
        void outsideImportsNameTheirPackages() {
            List<String> ext = (List<String>) container("java:pkg:org.example.lending.web").get("externalImports");
            assertEquals(List.of("jakarta.ws.rs", "org.springframework.web.bind.annotation"), ext);
            assertTrue(container("java:pkg:org.example.lending").get("externalImports") == null);
        }

        /** Kinds and Java's words for them. */
        @Test
        void kindsAndWords() {
            assertEquals("record", symbol(L + "Book").get("languageKind"));
            assertEquals("compact constructor", symbol(L + "Book.<init>").get("languageKind"));
            assertEquals("record component", symbol(L + "Book.title").get("languageKind"));
            assertEquals("enum constant", symbol(L + "Status.LENT").get("languageKind"));
            assertEquals("annotation type", symbol("java:org.example.lending.annotations#Audited").get("languageKind"));
            assertEquals("annotation element", symbol("java:org.example.lending.annotations#Audited.level").get("languageKind"));
            assertEquals("implicit class", symbol("java:(default)#Quick").get("languageKind"));
            assertEquals("5", symbol(L + "Library.LIMIT").get("value"));
        }

        /** Exported follows public, and protected in a class that another package may extend. */
        @Test
        void exportedFollowsTheModifiers() {
            assertEquals(true, symbol("java:org.example.lending.store#AbstractStore.get").get("exported"));
            assertEquals(false, symbol(L + "Ledger").get("exported"));
            assertEquals(false, symbol(L + "Library.store").get("exported"));
            assertEquals(true, symbol(L + "Library.NAME").get("exported"));
        }

        /** Javadoc links resolve to symbols of the map, in HTML and in Markdown. */
        @Test
        @SuppressWarnings("unchecked")
        void docLinksResolve() {
            Map<String, Object> doc = (Map<String, Object>) symbol(L + "Library").get("doc");
            assertEquals("Applies the lending rules to the books of a [Store](sym:java:org.example.lending.store#Store).", doc.get("summary"));
            assertEquals(List.of("[Loan](sym:java:org.example.lending#Loan)"), doc.get("seeAlso"));
            Map<String, Object> md = (Map<String, Object>) symbol(L + "Book").get("doc");
            assertEquals("javadoc", md.get("format"));
            assertTrue(md.get("summary").toString().contains("[BookId](sym:" + L + "BookId)"));
        }

        /** A method without a doc takes the doc of the method it overrides. */
        @Test
        void overridesInheritTheirDoc() {
            assertNotNull(symbol("java:org.example.lending.store#MemoryStore.all").get("doc"));
        }

        /** Spring MVC routes join the class's prefix, fold constants, and split methods. */
        @Test
        void springRoutes() {
            assertEquals(L.replace("#", ".web#") + "BookController.one", entry("http:GET /books/{id}").get("handler"));
            entry("http:PUT /books/{id}/loan");
            entry("http:DELETE /books/{id}/loan");
            entry("http:ANY /books/search");
            entry("http:GET /books");
        }

        /** JAX-RS resources count by an on-demand import, and a locator makes no entry. */
        @Test
        void jaxrsResources() {
            entry("http:POST /loans/{id}");
            entry("http:DELETE /loans/{id}");
            assertTrue(list("entryPoints").stream().noneMatch(e -> e.get("id").toString().contains("history")));
        }

        /** The launcher's forms of main: static, instance, and a compact source file. */
        @Test
        void mainMethods() {
            assertEquals("java:org.example.lending.cli#LendCtl.main", entry("cli:LendCtl").get("handler"));
            assertEquals("java:org.example.lending.cli#LendCtl.Admin.main", entry("cli:Admin").get("handler"));
            assertEquals("java:(default)#Quick.main", entry("cli:Quick").get("handler"));
        }

        /** JUnit 5 nested tests, JUnit 4, TestNG by class, and a Gradle test folder all count. */
        @Test
        void testsOfEveryFramework() {
            assertTrue(tests(L + "Library.borrow").contains("LibraryTest.Borrowing.refusesALentBook"));
            assertTrue(tests("java:org.example.lending.store#MemoryStore.save").contains("StoreTest.keepsABook"));
            assertTrue(tests("java:org.example.lending.cli#LendCtl.main").contains("LendCtlChecks.borrows"));
            assertTrue(tests("java:org.example.lending.web#BookController.borrow").contains("BookRoutesCheck.OneBook.lends"));
            assertTrue(tests(L + "Library.giveBack").isEmpty(), "a helper in a test class is no test");
        }

        /** Test files add no symbols. */
        @Test
        void testFilesAddNoSymbols() {
            assertTrue(list("symbols").stream().noneMatch(s -> s.get("id").toString().contains("LibraryTest")));
        }

        /** The notes name the split package, the processor, the syntax error and the module declaration. */
        @Test
        void notesNameWhatTheRunMet() {
            String all = String.join("\n", notes());
            assertTrue(all.contains("org.example.lending.report (lending-cli, lending-core)"), all);
            assertTrue(all.contains("lombok.Getter"), all);
            assertTrue(all.contains("drafts/Draft.java"), all);
            assertTrue(all.contains("module-info.java"), all);
            assertTrue(all.contains("javac could not resolve"), all);
        }
    }
}
