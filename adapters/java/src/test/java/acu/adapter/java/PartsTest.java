// Unit tests of the adapter's small parts: globs, JSON, Gradle files, paths,
// Markdown, file comments, the plugin check and the duplicate-class note.

package acu.adapter.java;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/** Tests the parts that need no fixture. */
class PartsTest {
    /** Globs match folders with {@code **} and names with {@code *}. */
    @Test
    void globsMatchWholePaths() {
        assertTrue(Glob.any("a/src/test/java/X.java", List.of("**/src/test/**")));
        assertTrue(Glob.any("LibraryTest.java", List.of("**/*Test.java")));
        assertFalse(Glob.any("a/LibraryTests/X.java", List.of("**/*Test.java")));
        assertFalse(Glob.any("src/x/Y.java", List.of("src/*.java")));
    }

    /** JSON reads back what it writes. */
    @Test
    void jsonReadsWhatItWrites() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("text", "a \"quoted\"\nline\u0001");
        m.put("list", List.of(1L, true, "é"));
        m.put("empty", Map.of());
        String s = Json.write(m);
        assertEquals(m, Json.parse(s));
        assertEquals("{\n  \"a\": []\n}\n", Json.write(Map.of("a", List.of())));
    }

    /** Gradle's srcDir and srcDirs give folders, and a test block marks its folders as tests. */
    @Test
    void gradleFoldersComeFromSrcDirs() {
        String g = """
                sourceSets {
                    main { java { srcDirs = ['src/main/java', "gen"] } }
                    integrationTest {
                        java.srcDir('src/it/java') // a comment with 'quotes'
                    }
                }
                """;
        Map<String, Boolean> want = new LinkedHashMap<>();
        want.put("src/main/java", false);
        want.put("gen", false);
        want.put("src/it/java", true);
        assertEquals(want, Projects.gradleFolders(g));
    }

    /** Route paths join with one slash and start with one. */
    @Test
    void pathsJoin() {
        assertEquals("/books/{id}", Plugins.join("/books", "{id}"));
        assertEquals("/books/{id}", Plugins.join("/books/", "/{id}"));
        assertEquals("/books", Plugins.join("/books", ""));
        assertEquals("/", Plugins.join("", ""));
        assertEquals("/x", Plugins.join("", "x"));
    }

    /** Markdown becomes paragraphs, lists, code and headings, with escapes. */
    @Test
    void markdownBecomesBlocks() {
        List<Map<String, Object>> b = Markdown.blocks(
                "# Title\n\nSome *soft* and **hard** `code` [web](https://x.org) a_b [x].\n\n- one\n- two\n\n```sh\nls\n```\n",
                i -> "");
        assertEquals("heading", b.get(0).get("type"));
        assertEquals("Some *soft* and **hard** `code` [web](https://x.org) a_b \\[x\\].", b.get(1).get("text"));
        assertEquals(List.of("one", "two"), b.get(2).get("items"));
        assertEquals("ls", b.get(3).get("code"));
        assertEquals("sh", b.get(3).get("language"));
    }

    /** A hole takes the text that the caller renders. */
    @Test
    void holesTakeTheirText() {
        assertEquals("see [X](sym:x)", Markdown.inline("see " + Markdown.OPEN + "0" + Markdown.CLOSE, i -> "[X](sym:x)"));
    }

    /** Code loses the indent that its lines share. */
    @Test
    void codeLosesItsSharedIndent() {
        assertEquals("a\n  b", Markdown.dedent("\n    a\n      b\n  \n"));
    }

    /** An unknown plugin fails, and the message names the known ones. */
    @Test
    void unknownPluginsFail() {
        Plugins.UnknownPlugin e = assertThrows(Plugins.UnknownPlugin.class, () -> Plugins.check(List.of("rails")));
        assertTrue(e.getMessage().contains("java-main, jaxrs, spring-mvc"));
    }

    /** A class that a second file declares again stays off the map, with a note. */
    @Test
    @SuppressWarnings("unchecked")
    void duplicateClassesGetANote(@TempDir Path dir) throws IOException {
        Files.createDirectories(dir.resolve("a/p"));
        Files.createDirectories(dir.resolve("b/p"));
        Files.writeString(dir.resolve("a/p/X.java"), "package p;\n/** One. */\npublic class X {}\n");
        Files.writeString(dir.resolve("b/p/X.java"), "package p;\n/** Two. */\npublic class X {}\n");
        Map<String, Object> req = new LinkedHashMap<>();
        req.put("protocol", 1L);
        req.put("root", dir.toString());
        Map<String, Object> doc = Extractor.extract(Request.of(req));
        List<Map<String, Object>> syms = (List<Map<String, Object>>) doc.get("symbols");
        assertEquals(1, syms.size());
        assertEquals("a/p/X.java", ((Map<String, Object>) syms.get(0).get("location")).get("path"));
        Map<String, Object> meta = (Map<String, Object>) doc.get("meta");
        Map<String, Object> adapter = ((List<Map<String, Object>>) meta.get("adapters")).get(0);
        assertTrue(String.join("\n", (List<String>) adapter.get("notes")).contains("p.X (b/p/X.java)"));
    }

    /** A file's own comment sits above its first token; a licence header and a type's doc stay out. */
    @Test
    void fileCommentsSkipLicencesAndTypeDocs() {
        String plain = "// Holds the loans.\n// Second line.\n\npackage p;\n";
        assertEquals("Holds the loans.\nSecond line.", FileComment.text(plain, plain.indexOf("package"), false, false));
        String licence = "/*\n * Copyright 2026 Someone.\n */\n\n/* Reads the books. */\npackage p;\n";
        assertEquals("Reads the books.", FileComment.text(licence, licence.indexOf("package"), false, false));
        String onlyLicence = "/* Licensed under the Apache License. */\npackage p;\n";
        assertEquals(null, FileComment.text(onlyLicence, onlyLicence.indexOf("package"), false, false));
        String typeDoc = "/** The type's doc. */\nclass X {}\n";
        assertEquals(null, FileComment.text(typeDoc, typeDoc.indexOf("class"), true, false));
        String touching = "// About X.\nclass X {}\n";
        assertEquals(null, FileComment.text(touching, touching.indexOf("class"), true, false));
        String apart = "// A compact file.\n\n/** Runs. */\nvoid main() {}\n";
        assertEquals("A compact file.", FileComment.text(apart, apart.indexOf("void"), true, false));
        String packageDoc = "/** The package. */\npackage p;\n";
        assertEquals(null, FileComment.text(packageDoc, packageDoc.indexOf("package"), false, true));
    }

    /** A file comment becomes a plain doc whose summary holds the first sentence. */
    @Test
    @SuppressWarnings("unchecked")
    void fileCommentsBecomePlainDocs() {
        Map<String, Object> doc = FileComment.doc("Holds the *loans*. It reads\nthe ledger.\n\nA second part.");
        assertEquals("plain", doc.get("format"));
        assertEquals("Holds the \\*loans\\*.", doc.get("summary"));
        List<Map<String, Object>> blocks = (List<Map<String, Object>>) doc.get("description");
        assertEquals(2, blocks.size());
        assertEquals("Holds the \\*loans\\*. It reads the ledger.", blocks.get(0).get("text"));
    }

    /** A request in another protocol fails. */
    @Test
    void otherProtocolsFail() {
        assertThrows(IllegalArgumentException.class, () -> Request.of(Map.of("protocol", 2L, "root", "/")));
    }
}
