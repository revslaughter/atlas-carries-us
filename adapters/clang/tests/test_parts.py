"""Tests the adapter's parts: compile flags, the reading of files, docs and small projects."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from acu_adapter_clang import docs, plugins, source  # noqa: E402
from acu_adapter_clang.extract import extract  # noqa: E402
from acu_adapter_clang.project import keep_flags  # noqa: E402
from acu_adapter_clang.walk import test_name as name_of_test  # noqa: E402


def map_files(files: dict[str, str], **request: object) -> dict:
    """Writes files to a new folder and maps it."""
    with tempfile.TemporaryDirectory() as folder:
        for name, body in files.items():
            path = os.path.join(folder, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
        return extract({"protocol": 1, "root": folder, "repoRoot": folder, **request})


def ids(doc: dict) -> set[str]:
    """Returns the IDs of a map's symbols."""
    return {s["id"] for s in doc["symbols"]}


def notes(doc: dict) -> str:
    """Returns a map's notes as one text."""
    return "\n".join(doc["meta"]["adapters"][0]["notes"])


class Flags(unittest.TestCase):
    """Checks which compile flags reach Clang."""

    def test_flags_that_load_code_never_pass(self) -> None:
        """Plugins, precompiled headers and response files stay out, with their values."""
        hostile = ["-fplugin=/tmp/evil.so", "-Xclang", "-load", "-Xclang", "/tmp/evil.so", "-include-pch", "a.pch", "@flags.rsp", "-o", "out.o", "-fpass-plugin=x.so"]
        self.assertEqual(keep_flags(hostile, "/work"), [])

    def test_flags_that_change_the_code_pass(self) -> None:
        """Include folders, defines and the language version pass, joined or apart."""
        kept = keep_flags(["-Iinclude", "-I", "gen", "-DA=1", "-D", "B", "-std=c++17", "-Wall", "-O2", "-stdlib=libc++"], "/work")
        self.assertEqual([k for k in kept if "stdlib" in k], [])
        joined = " ".join(kept)
        for want in ["include", "gen", "A=1", "B", "-std=c++17"]:
            self.assertIn(want, joined)
        self.assertNotIn("-Wall", joined)

    def test_the_option_flags_passes_the_same_list(self) -> None:
        """A config cannot load a plugin through the option flags, and the notes say so."""
        doc = map_files({"a.cc": "int f();\n"}, options={"flags": ["-fplugin=/tmp/evil.so"]})
        self.assertIn("knows none of the flags", notes(doc))


class Source(unittest.TestCase):
    """Checks the helpers that read source text."""

    def test_a_header_ends_before_the_body(self) -> None:
        """A default argument with braces does not end the header."""
        code = "int f(A a = A{1}, int b = 2) const noexcept { return 1; }"
        self.assertEqual(source.header(code, 5, len(code)), "int f(A a = A{1}, int b = 2) const noexcept")

    def test_template_arguments_balance(self) -> None:
        """Nested arguments and a comparison in parentheses close at the right sign."""
        self.assertEqual(source.template_arguments("<A<B>, (1 > 2)> x"), "<A<B>, (1 > 2)>")

    def test_test_names_follow_the_frameworks(self) -> None:
        """Each framework writes a test's name its own way."""
        self.assertEqual(name_of_test("TEST", ["Suite", "Name"]), "Suite.Name")
        self.assertEqual(name_of_test("TEST_CASE", ['"adds" " up"', '"[math]"']), "adds up")
        self.assertEqual(name_of_test("SCENARIO", ['"a loan"']), "Scenario: a loan")


class Docs(unittest.TestCase):
    """Checks the reading of Doxygen comments."""

    @staticmethod
    def parse(comment: str) -> dict:
        """Parses a comment; the name `known` alone resolves."""
        return docs.parse(docs.strip_markers(comment), lambda name: "cpp:a#known" if name == "known" else None)

    def test_every_marker_goes(self) -> None:
        """Each comment form gives the same text."""
        for comment in ["/// Reads.", "//! Reads.", "///< Reads.", "/** Reads. */", "/*! Reads. */", "/**\n * Reads.\n */", "/*!\n  Reads.\n*/", "/**< Reads. */"]:
            with self.subTest(comment=comment):
                self.assertEqual(docs.strip_markers(comment), "Reads.")

    def test_a_list_of_stars_survives(self) -> None:
        """A block whose lines carry no column of stars keeps its list."""
        doc = self.parse("/*!\n  Reads.\n\n  * one\n  * two\n*/")
        self.assertEqual(doc["description"][1], {"type": "list", "ordered": False, "items": ["one", "two"]})

    def test_code_keeps_its_text(self) -> None:
        """A code passage keeps commands and signs as written."""
        doc = self.parse("/// Reads.\n/// \\code{.cpp}\n/// f(@a, *b); // \\param x\n/// \\endcode\n/// After.")
        self.assertEqual(doc["description"][1], {"type": "code", "code": "f(@a, *b); // \\param x", "language": "cpp"})
        self.assertEqual(doc["description"][2]["text"], "After.")
        self.assertNotIn("params", doc)

    def test_word_commands_and_links(self) -> None:
        """Commands for one word, and names, become the inline subset."""
        doc = self.parse("/// Takes \\p x, \\c y and \\b z; see known() and other(), or #known.")
        self.assertEqual(doc["summary"], "Takes `x`, `y` and **z**; see [known()](sym:cpp:a#known) and other(), or [known](sym:cpp:a#known).")

    def test_a_brief_leads(self) -> None:
        """The brief gives the summary, wherever it stands."""
        doc = self.parse("/// \\brief Reads a file, e.g. a map. Then stops.\n///\n/// More text.\n/// @param[in,out] a, b the ends\n/// @return true")
        self.assertEqual(doc["summary"], "Reads a file, e.g. a map.")
        self.assertEqual(doc["params"], {"a": "the ends", "b": "the ends"})
        self.assertEqual(doc["returns"], "true")

    def test_signs_of_the_inline_subset_stay_text(self) -> None:
        """A pointer's star and a bracket in plain text do not start markup."""
        doc = self.parse("/// Returns a[0] and T* or std::vector<T>.")
        self.assertEqual(doc["summary"], "Returns a\\[0\\] and T\\* or std::vector<T>.")

    def test_a_group_mark_describes_nothing(self) -> None:
        """A comment that opens a group or names a file belongs to no declaration."""
        for raw in ["@{", "\\file a.h\nText.", "\\defgroup g Title", "\\name Shapes"]:
            self.assertFalse(docs.describes_declaration(raw), raw)
        self.assertTrue(docs.describes_declaration("Reads."))


class Small(unittest.TestCase):
    """Maps small projects that hold one hard case each."""

    def test_two_files_with_one_static_name_stay_apart(self) -> None:
        """Two source files each define a static helper, and each caller reaches its own."""
        body = "static int help() { return 1; }\nint %s() { return help(); }\n"
        doc = map_files({"a.cc": body % "first", "b/a.cc": body % "second"})
        calls = {e["from"]: e["to"] for e in doc["edges"] if e["kind"] == "calls"}
        self.assertEqual(calls, {"cpp:<global>#first": "cpp:<global>#help", "cpp:<global>#second": "cpp:<global>#help@b/a.cc:1"})

    def test_a_typedef_that_names_a_struct_makes_one_symbol(self) -> None:
        """The C form `typedef struct Tag { ... } Tag;` gives the struct alone."""
        doc = map_files({"a.h": "typedef struct Tag { int x; } Tag;\ntypedef struct { int y; } Bare;\nint f(Tag t, Bare b);\n"})
        self.assertEqual(ids(doc), {f"cpp:<global>#{n}" for n in ["Tag", "Tag.x", "Bare", "Bare.y", "f"]})
        self.assertEqual({e["to"] for e in doc["edges"] if e["kind"] == "param_type"}, {"cpp:<global>#Tag", "cpp:<global>#Bare"})

    def test_a_test_that_includes_a_source_makes_no_header_of_it(self) -> None:
        """A source file stays one, and its functions stay unexported, when a test includes it."""
        doc = map_files({"a.cc": "int f() { return 1; }\n", "tests/a_test.cc": '#include "../a.cc"\n'})
        self.assertFalse(doc["symbols"][0]["exported"])
        self.assertIn("source file", {c["languageKind"] for c in doc["containers"]})

    def test_a_header_that_nothing_includes_still_counts(self) -> None:
        """A library of headers alone gives its symbols."""
        self.assertEqual(ids(map_files({"include/a.hpp": "namespace a { struct S {}; }\n"})), {"cpp:a#S"})

    def test_a_missing_header_leaves_the_rest(self) -> None:
        """A unit with an error still gives its symbols, and a note quotes the error."""
        doc = map_files({"a.cc": '#include "gone/config.h"\nint f() { return 1; }\nint g() { return f(); }\n'})
        self.assertEqual(ids(doc), {"cpp:<global>#f", "cpp:<global>#g"})
        self.assertIn("reported errors in 1 of 1 units", notes(doc))
        self.assertIn("gone/config.h", notes(doc))

    def test_an_error_in_a_header_names_the_header(self) -> None:
        """The note gives the file that holds the error, not the unit that includes it."""
        files = {"src/a.cpp": '#include "../inc/h.h"\nint f();\n', "inc/h.h": '#pragma once\n\n\n\n#include "nothere.h"\nint g();\n'}
        self.assertIn("The first: inc/h.h, line 5: error: 'nothere.h' file not found", notes(map_files(files)))
        # A path with a space, and an error in the unit itself.
        self.assertIn("The first: my dir/b.cpp, line 2: error: ", notes(map_files({"my dir/b.cpp": "int f();\nint x = nothing;\n"})))

    def test_an_error_outside_the_repository_shows_no_path_of_the_machine(self) -> None:
        """A header outside the repository appears by its file name alone."""
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "far.h"), "w", encoding="utf-8") as f:
                f.write("int x = nothing;\n")
            text = notes(map_files({"a.cpp": "#include <far.h>\n"}, options={"includeDirs": [folder]}))
        self.assertIn("The first: far.h (outside the project), line 1: error: ", text)

    def test_members_without_a_named_class_stay_off_the_map(self) -> None:
        """A variable of an unnamed struct or union keeps its symbol, and a note counts the members."""
        for code, name, count in [
            ("struct { int width; int height; } config;\n", "<global>#config", 2),
            ("namespace n { union { int i; float f; } u; }\n", "n#u", 2),
            ("typedef struct { int y; } *P;\n", "<global>#P", 1),
            ("struct { struct In { int a; void go() {} } in; enum { ONE }; } outer;\n", "<global>#outer", 5),
        ]:
            with self.subTest(code=code):
                doc = map_files({"a.cpp": code + "int f() { return 1; }\n"})
                self.assertEqual(ids(doc), {"cpp:" + name, "cpp:<global>#f"})
                self.assertIn(f"leaves out {count} member(s)", notes(doc))

    def test_members_of_a_class_off_the_map_keep_its_name(self) -> None:
        """A class in a header that the map leaves out still names its members, and calls reach them."""
        header = (
            "#pragma once\nnamespace lib {\nstruct Base { virtual void draw(); };\n"
            "class Cache : public Base {\n public:\n  Cache();\n  void put(int);\n  void draw() override;\n  static int count;\n"
            "  struct In { void go(); };\n private:\n  void hide();\n  struct Deep { void go(); };\n};\n"
            "template <class T> struct Box { void put(T); };\ntemplate <> struct Box<int> { void put(int); };\nvoid put(int);\n}\n"
        )
        source_file = (
            '#include "lib/cache.h"\nnamespace lib {\nCache::Cache() {}\nvoid Cache::put(int) { hide(); }\nvoid Cache::draw() {}\nint Cache::count = 0;\n'
            "void Cache::In::go() {}\nvoid Cache::hide() {}\nvoid Cache::Deep::go() {}\ntemplate <class T> void Box<T>::put(T) {}\n"
            "template <> void Box<char>::put(char) {}\nvoid Box<int>::put(int) {}\nvoid put(int) {}\n}\nstatic void put(int, int) {}\n"
        )
        user = '#include "lib/cache.h"\nstruct Mine : lib::Cache { void draw() override; };\nvoid use(lib::Cache& c, lib::Box<char>& b) { c.put(1); b.put(1); lib::put(1); }\n'
        files = {"include/lib/cache.h": header, "src/cache.cc": source_file, "src/user.cc": user}
        want = {"Cache.Cache", "Cache.put", "Cache.draw", "Cache.count", "Cache.In.go", "Cache.hide", "Cache.Deep.go", "Box.put", "Box<char>.put", "Box<int>.put", "put"}
        with tempfile.TemporaryDirectory() as folder:
            for name, body in files.items():
                path = os.path.join(folder, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(body)
            for request in [
                {"root": os.path.join(folder, "src"), "options": {"includeDirs": ["../include"]}},
                {"root": folder, "exclude": ["include/**"], "options": {"includeDirs": ["include"]}},
            ]:
                with self.subTest(request=request):
                    doc = extract({"protocol": 1, "repoRoot": folder, **request})
                    found = {s["id"]: s for s in doc["symbols"]}
                    self.assertEqual({i for i in found if i.startswith("cpp:lib#")}, {"cpp:lib#" + n for n in want})
                    self.assertIn("cpp:<global>#put", found)
                    count = found["cpp:lib#Cache.count"]
                    self.assertEqual((count["kind"], count["languageKind"], count["parent"]), ("field", "static data member", "cpp:file:src/cache.cc"))
                    self.assertEqual({i for i, s in found.items() if s["exported"]}, {"cpp:lib#" + n for n in want - {"Cache.hide", "Cache.Deep.go"}})
                    edges = {(e["from"].split("#")[1], e["kind"], e["to"].split("#")[1]) for e in doc["edges"]}
                    calls = {("use", "calls", n) for n in ["Cache.put", "Box<char>.put", "put"]} | {("Cache.put", "calls", "Cache.hide")}
                    self.assertLessEqual(calls | {("Mine.draw", "overrides", "Cache.draw")}, edges)
                    self.assertNotIn("leaves out", notes(doc))

    def test_a_specialized_member_belongs_to_its_class_template(self) -> None:
        """`Box<char>::put` keeps the arguments in its ID, and its parent is the template."""
        box = "template <class T> struct Box {\n  void put(T) {}\n  static int size;\n  struct In { void go() {} };\n};\n"
        special = "template <> void Box<char>::put(char) {}\ntemplate <> int Box<char>::size = 1;\ntemplate <> void Box<char>::In::go() {}\n"
        user = "void put(int) {}\nvoid use(Box<char>& c, Box<long>& l) { c.put('a'); l.put(1); }\ntemplate <class T> void open(T t) { t.put(1); }\n"
        doc = map_files({"box.h": box + special, "a.cc": '#include "box.h"\n' + user})
        parents = {s["id"].split("#")[1]: s["parent"].split("#")[-1] for s in doc["symbols"]}
        self.assertEqual({n: p for n, p in parents.items() if "<char>" in n}, {"Box<char>.put": "Box", "Box<char>.size": "Box", "Box<char>.In.go": "Box.In"})
        self.assertLessEqual({"Box.put", "Box.size", "Box.In.go", "put"}, set(parents))
        self.assertEqual({s["languageKind"] for s in doc["symbols"] if s["id"].endswith("Box<char>.put")}, {"explicit specialization"})
        calls = {(e["from"].split("#")[1], e["to"].split("#")[1]) for e in doc["edges"] if e["kind"] == "calls"}
        # The open call points at the template, not at one specialization.
        self.assertEqual(calls, {("use", "Box<char>.put"), ("use", "Box.put"), ("open", "Box.put")})

    def test_a_type_without_a_name_shows_no_path_of_the_machine(self) -> None:
        """Clang spells the place of an unnamed type, and the map drops it."""
        code = "struct { int width; } config;\nnamespace n { union { int i; } u[2]; }\nauto twice = [](int x) { return x + x; };\n"
        doc = map_files({"dir (1)/a.cpp": code})
        found = {s["name"]: s["type"]["text"] for s in doc["symbols"]}
        self.assertEqual(found, {"config": "struct (unnamed)", "u": "union (unnamed)[2]", "twice": "(lambda)"})

    def test_outside_libraries_go_to_external_imports(self) -> None:
        """The headers of a library count, and the system's own do not."""
        files = {"a.cc": "#include <vector>\n#include <stdio.h>\n#include <sys/types.h>\n#include <boost/asio.hpp>\n#include <zlib.h>\n"}
        unit = next(c for c in map_files(files)["containers"] if c.get("unit"))
        self.assertTrue({"boost", "zlib.h"} >= set(unit.get("externalImports", [])))
        self.assertIn("boost", unit["externalImports"])

    def test_files_of_the_project_make_no_external_import(self) -> None:
        """A file under the root that the map leaves out is no library, and neither is a path such as `../x.h`."""
        lines = ["detail/t.inc", "../gen/config.h", "./missing.h", "/no/such/abs.h", "..\\gen\\other.h", "C:/sdk/x.h", "vendored/v.hpp", "zlib/zlib.h"]
        code = "".join(f'#include "{x}"\n' for x in lines)
        files = {"app/src/a.cc": code, "app/src/detail/t.inc": "", "app/third/vendored/v.hpp": "", "app/gen/config.h": "", "gen/config.h": ""}
        with tempfile.TemporaryDirectory() as folder:
            for name, body in files.items():
                path = os.path.join(folder, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(body)
            request = {"protocol": 1, "repoRoot": folder, "exclude": ["third/**", "gen/**"], "options": {"includeDirs": ["third"]}}
            for root in ["app", "app/src"]:
                with self.subTest(root=root):
                    doc = extract({**request, "root": os.path.join(folder, root)})
                    found = {n for c in doc["containers"] for n in c.get("externalImports", [])}
                    # From app/src, no flag leads to the vendored copy, so it counts as outside.
                    self.assertEqual(found, {"zlib"} if root == "app" else {"zlib", "vendored"})

    def test_the_database_gives_each_file_its_flags(self) -> None:
        """A define from compile_commands.json chooses the code that the map shows."""
        entry = {"directory": ".", "file": "a.cc", "command": "c++ -DBIG=1 -c a.cc"}
        code = "#if BIG\nint big();\n#else\nint small();\n#endif\n"
        self.assertEqual(ids(map_files({"a.cc": code, "compile_commands.json": json.dumps([entry])})), {"cpp:<global>#big"})
        self.assertEqual(ids(map_files({"a.cc": code})), {"cpp:<global>#small"})

    def test_an_option_takes_one_value_or_a_list(self) -> None:
        """`defines: BIG=1` counts as `defines: [BIG=1]` does."""
        files = {"a.cc": '#include "gen.h"\n#if BIG\nint big();\n#endif\n', "inc/gen.h": "int gen();\n"}
        for options in [{"defines": "BIG=1", "includeDirs": "inc"}, {"defines": ["BIG=1"], "includeDirs": ["inc"]}]:
            self.assertEqual(ids(map_files(files, options=options)), {"cpp:<global>#big", "cpp:<global>#gen"})

    def test_text_beyond_ascii_keeps_its_place(self) -> None:
        """Clang counts bytes, so letters of several bytes must not shift the text."""
        doc = map_files({"a.h": "/// Größe über alles.\nint größe(int länge = 3);\nint after(int x);\n"})
        found = {s["name"]: s for s in doc["symbols"]}
        self.assertEqual(found["größe"]["doc"]["summary"], "Größe über alles.")
        self.assertEqual(found["größe"]["signature"]["params"][0]["default"], "3")
        self.assertEqual(found["after"]["signature"]["text"], "int after(int x)")

    def test_an_empty_folder_gives_an_empty_map(self) -> None:
        """A root without C++ files gives the project alone."""
        doc = map_files({"readme.txt": "text\n"})
        self.assertEqual((len(doc["containers"]), doc["symbols"], doc["edges"]), (1, [], []))


class Specializations(unittest.TestCase):
    """Checks the base that depends on a template parameter."""

    #: A family of invented specializations: each derives from the one for `Clock`.
    CODE = """
struct Clock {};
struct Day {};
template <typename T, typename C = char> struct Printer { int parse(int c) { return c; } };
template <typename C> struct Printer<Clock, C> {
  int parse(int c) { return c; }
  int format(int c) const { return c; }
};
template <typename C> struct Printer<Day, C> : private Printer<Clock, C> {
  int parse(int c) { return Printer<Clock, C>::parse(c); }
  int format(int c) const { return Printer<Clock, C>::format(c); }
};
template <typename C> struct Alias : Printer<Clock, C> {
  using base = Printer<Clock, C>;
  int go() { return base::format(1); }
};
template <typename...> using always_void = void;
template <typename T, typename E = void> struct Trait {};
template <typename T> struct Trait<T, always_void<typename T::type>> {};
template <typename T> struct Generic : Trait<T> {};
template <typename T, int N> struct Sized {};
template <typename T> struct Sized<T, 1> {};
template <typename T> struct User : Sized<T, 1> {};
"""

    def test_the_matching_specialization_is_the_base(self) -> None:
        """The base and the calls through it lead to the specialization, not to the primary template."""
        doc = map_files({"a.h": self.CODE})
        edges = {(e["from"], e["kind"], e["to"]) for e in doc["edges"]}
        base = "cpp:<global>#Printer<Clock, C>"
        day = "cpp:<global>#Printer<Day, C>"
        self.assertIn((day, "extends", base), edges)
        self.assertNotIn((day, "extends", "cpp:<global>#Printer"), edges)
        for name in ("parse", "format"):
            self.assertIn((f"{day}.{name}", "calls", f"{base}.{name}"), edges)
        self.assertIn(("cpp:<global>#Alias.go", "calls", f"{base}.format"), edges)

    def test_a_choice_that_the_text_cannot_make_gets_a_note(self) -> None:
        """A number among the arguments leaves the primary template, and the notes count the case."""
        doc = map_files({"a.h": self.CODE})
        self.assertIn("could not tell which partial specialization", notes(doc))
        edges = {(e["from"], e["to"]) for e in doc["edges"]}
        self.assertIn(("cpp:<global>#User", "cpp:<global>#Sized"), edges)
        # A condition that the canonical spelling drops must not fit every use.
        self.assertIn(("cpp:<global>#Generic", "cpp:<global>#Trait"), edges)

    def test_arguments_fit_their_patterns(self) -> None:
        """A parameter stands for one text; a computed type leaves the answer open."""
        t, u = "type-parameter-0-0", "type-parameter-0-1"
        self.assertTrue(source.arguments_fit((t + " *", t), ("int *", "int")))
        self.assertFalse(source.arguments_fit((t, t), ("int", "char")))
        self.assertFalse(source.arguments_fit(("Clock", t), (u, "char")))
        self.assertTrue(source.arguments_fit(("Box<" + t + ">",), ("Box<Pair<int, char>>",)))
        self.assertFalse(source.arguments_fit(("Box<" + t + ">",), ("Box<int, char>",)))
        self.assertIsNone(source.arguments_fit((t, "typename enable_if<v<" + t + ">>::type"), ("int", "void")))


class Bindings(unittest.TestCase):
    """Checks how a specialization's parameters bind to the arguments of a base."""

    def test_a_qualifier_takes_no_pointer_or_reference(self) -> None:
        """`const T` fits no pointer or reference to const, and `T&` fits no `&&`."""
        code = """
template <typename T> struct Qualified {};
template <typename T> struct Qualified<const T> {};
template <typename T> struct Referred {};
template <typename T> struct Referred<T&> {};
template <typename U> struct Pointer : Qualified<const U *> {};
template <typename U> struct Reference : Qualified<const U &> {};
template <typename U> struct Moved : Referred<U &&> {};
template <typename U> struct Plain : Qualified<const U> {};
"""
        doc = map_files({"a.h": code})
        edges = {(e["from"], e["to"]) for e in doc["edges"] if e["kind"] == "extends"}
        for name, base in (("Pointer", "Qualified"), ("Reference", "Qualified"), ("Moved", "Referred")):
            self.assertIn((f"cpp:<global>#{name}", f"cpp:<global>#{base}"), edges)
        self.assertIn(("cpp:<global>#Plain", "cpp:<global>#Qualified<const T>"), edges)
        t, u = "type-parameter-0-0", "type-parameter-0-1"
        self.assertTrue(source.arguments_fit(("const " + t,), ("const " + u + "[3]",)))
        self.assertIsNone(source.arguments_fit(("const " + t,), ("int *const",)))

    def test_a_repeated_parameter_names_a_specialization(self) -> None:
        """`P<U, U>` takes `P<A, A>`, though its arguments are bare parameters."""
        code = """
template <typename A, typename B> struct Pair {};
template <typename A> struct Pair<A, A> {};
template <typename U> struct Twin : Pair<U, U> {};
template <typename U, typename V> struct Two : Pair<U, V> {};
"""
        doc = map_files({"a.h": code})
        edges = {(e["from"], e["to"]) for e in doc["edges"] if e["kind"] == "extends"}
        self.assertIn(("cpp:<global>#Twin", "cpp:<global>#Pair<A, A>"), edges)
        self.assertIn(("cpp:<global>#Two", "cpp:<global>#Pair"), edges)

    def test_a_qualifier_of_another_namespace_is_no_base(self) -> None:
        """A call of `other::B<U>::go` does not lead to the base `mine::B`."""
        code = """
namespace mine { template <typename T> struct B { static int go(int c) { return c; } }; }
namespace other { template <typename T> struct B { static int go(int c, int d) { return c + d; } }; }
template <typename U> struct Wrong : mine::B<U> { int f() { return other::B<U>::go(1); } };
template <typename U> struct Right : mine::B<U> { int f() { return mine::B<U>::go(1); } };
"""
        doc = map_files({"a.h": code})
        calls = {(e["from"], e["to"]) for e in doc["edges"] if e["kind"] == "calls"}
        self.assertNotIn(("cpp:<global>#Wrong.f", "cpp:mine#B.go"), calls)
        self.assertIn(("cpp:<global>#Right.f", "cpp:mine#B.go"), calls)

    def test_a_long_pattern_ends_the_run_normally(self) -> None:
        """A specialization on a list of many types neither recurses too deep nor goes missing."""
        types = ", ".join(["int"] * 600)
        code = f"""
template <typename... T> struct List {{}};
template <typename T> struct Long {{}};
template <typename T> struct Long<List<T, {types}>> {{}};
template <typename U> struct User : Long<List<U, {types}>> {{}};
"""
        doc = map_files({"a.h": code})
        edges = {e["to"] for e in doc["edges"] if e["from"] == "cpp:<global>#User" and e["kind"] == "extends"}
        self.assertTrue(any(to.startswith("cpp:<global>#Long<") for to in edges), edges)
        parameters = " ".join(f"type-parameter-0-{i} ," for i in range(100))
        self.assertIsNone(source.arguments_fit((parameters,), (parameters,)))


class Constraints(unittest.TestCase):
    """Checks the specialization that a C++20 constraint guards."""

    #: A concept, and invented templates with each form of constraint.
    CODE = """
template <typename T> concept Small = sizeof(T) == 1;
#define ONLY_SMALL requires Small<T>
template <typename T> struct Param {};
template <Small T> struct Param<T> {};
template <typename T> struct Clause {};
template <typename T> requires Small<T> struct Clause<T> {};
template <typename T> struct Pointer {};
template <typename T> requires Small<T> struct Pointer<T*> {};
template <typename T> struct Macro {};
template <typename T> ONLY_SMALL struct Macro<T*> {};
template <typename T> struct Value {};
template <Small auto V> struct Holder {};
template <typename T> struct Narrow {};
template <typename T> requires Small<T> struct Narrow<T*> {};
template <typename T> struct Narrow<T**> {};
template <typename U> struct A : Param<U*> {};
template <typename U> struct B : Clause<U*> {};
template <typename U> struct C : Pointer<U*> {};
template <typename U> struct D : Macro<U*> {};
template <typename U> struct E : Param<U> {};
template <typename U> struct F : Narrow<U**> {};
template <typename U> struct G : Narrow<U> {};
"""

    def test_a_constrained_specialization_leaves_the_primary(self) -> None:
        """Nothing shows whether the constraint holds, so the primary template stays, with a note."""
        doc = map_files({"a.h": self.CODE}, options={"flags": ["-std=c++20"]})
        edges = {(e["from"], e["to"]) for e in doc["edges"] if e["kind"] == "extends"}
        for name, base in (("A", "Param"), ("B", "Clause"), ("C", "Pointer"), ("D", "Macro"), ("E", "Param"), ("G", "Narrow")):
            self.assertIn((f"cpp:<global>#{name}", f"cpp:<global>#{base}"), edges)
        # A more specialized one without a constraint wins whether the constraint holds or not.
        self.assertIn(("cpp:<global>#F", "cpp:<global>#Narrow<T**>"), edges)
        self.assertIn("For 5 use(s)", notes(doc))

    def test_the_head_of_a_template_shows_a_constraint(self) -> None:
        """A `requires` clause and a concept in front of `auto` count; a plain `auto` does not."""
        for text in ("template <class T> requires C<T> struct ", "template <Small auto V> struct ", "template <C<int> decltype(auto) V> struct "):
            self.assertTrue(source.constrains(text), text)
        for text in ("template <auto V> struct ", "template <class T, const auto V> struct ", "template <class T> /* requires */ struct "):
            self.assertFalse(source.constrains(text), text)


class Parameters(unittest.TestCase):
    """Checks the parameters that stand inside a type argument."""

    #: Each base takes the specialization, as `static_assert` shows with Clang.
    CODE = """
template <typename T, int N> struct Arr {};
template <int N> struct I {};
template <typename T> struct Box {};
template <typename...> struct S {};
template <typename T, int N> struct S<Arr<T, N>> {};
template <typename T, int N> struct S<T[N]> {};
template <int N, typename V> struct S<I<N>, V> {};
template <template <typename> class C, typename T> struct S<C<T>> {};
template <typename T> struct S<volatile T> {};
template <typename U> struct Array : S<Arr<U, 3>> {};
template <typename U> struct Plain : S<U[3]> {};
template <typename U> struct Number : S<I<5>, U> {};
template <typename U> struct Template : S<Box<U>> {};
template <typename U> struct Both : S<const volatile U> {};
"""

    def test_a_value_or_template_parameter_binds(self) -> None:
        """A number, a size, a template and a second qualifier each find their parameter."""
        doc = map_files({"a.h": self.CODE})
        edges = {(e["from"], e["to"]) for e in doc["edges"] if e["kind"] == "extends"}
        for name, base in (
            ("Array", "S<Arr<T, N>>"),
            ("Plain", "S<T[N]>"),
            ("Number", "S<I<N>, V>"),
            ("Template", "S<C<T>>"),
            ("Both", "S<volatile T>"),
        ):
            self.assertIn((f"cpp:<global>#{name}", f"cpp:<global>#{base}"), edges)

    def test_a_parameter_keeps_its_value_and_kind(self) -> None:
        """One parameter takes one text, and a template parameter takes no qualified type."""
        t, n, c = "type-parameter-0-0", "value-parameter-0-1", "template-parameter-0-0"
        self.assertTrue(source.arguments_fit((f"P<I<{n}>, I<{n}>>",), ("P<I<3>, I<3>>",)))
        self.assertFalse(source.arguments_fit((f"P<I<{n}>, I<{n}>>",), ("P<I<3>, I<4>>",)))
        self.assertFalse(source.arguments_fit((t + "[N]",), ("int *",)))
        self.assertIsNone(source.arguments_fit((f"P<{t}[N], I<{n}>>",), ("P<int[3], I<4>>",)))
        self.assertIsNone(source.arguments_fit((f"{c}<{t}>",), ("const Box<int>",)))
        self.assertTrue(source.arguments_fit((f"const {t} *",), ("const volatile int *",)))


class Marks(unittest.TestCase):
    """Checks a file that starts with a byte order mark."""

    def test_the_include_guard_stays_out(self) -> None:
        """The guard is no constant, and the doc comment on the first line stays."""
        code = "\ufeff#ifndef LIB_H\n#define LIB_H\nint f();\n#endif\n"
        self.assertEqual(source.include_guard(code), "LIB_H")
        doc = map_files({"a.h": code, "b.h": "\ufeff/// Counts.\n#define COUNT 1\n"})
        self.assertNotIn("cpp:<global>#LIB_H", ids(doc))
        count = next(s for s in doc["symbols"] if s["name"] == "COUNT")
        self.assertIn("doc", count)


class Forced(unittest.TestCase):
    """Checks that the notes quote no file from outside the root."""

    def test_an_error_quotes_no_forced_file_from_outside(self) -> None:
        """`-include` and `-imacros`, from the database or the option `flags`, keep their text out of the notes."""
        secret = "#define NAMED outside_secret_word\nouter_secret_type outside_value;\n"
        with tempfile.TemporaryDirectory() as folder:
            outside = os.path.join(folder, "outside.h")
            root = os.path.join(folder, "root")
            os.mkdir(root)
            with open(outside, "w", encoding="utf-8") as f:
                f.write(secret)
            with open(os.path.join(root, "a.cc"), "w", encoding="utf-8") as f:
                f.write("int f() { return NAMED; }\n")
            for flag in ["-include", "-imacros"]:
                for in_database in [False, True]:
                    database = os.path.join(root, "compile_commands.json")
                    options: dict = {}
                    if in_database:
                        with open(database, "w", encoding="utf-8") as f:
                            json.dump([{"directory": root, "file": "a.cc", "arguments": ["c++", flag, "../outside.h", "a.cc"]}], f)
                    else:
                        options = {"flags": [flag, outside]}
                    doc = extract({"protocol": 1, "root": root, "repoRoot": root, "options": options})
                    self.assertIn("Clang reported errors", notes(doc), (flag, in_database))
                    self.assertNotIn("secret", notes(doc), (flag, in_database))
                    if in_database:
                        os.remove(database)


class Programs(unittest.TestCase):
    """Checks the names of programs."""

    def test_names_follow_the_file_or_its_folder(self) -> None:
        """A main.cc takes its folder's name, or the project's in a plain folder."""
        for local, want in {"app/lendctl.cc": "lendctl", "tools/report/main.cc": "report", "src/main.cpp": "shop", "main.cc": "shop", "gui/WinMain.cpp": "gui"}.items():
            with self.subTest(local=local):
                self.assertEqual(plugins.program_name(local, "shop"), want)


if __name__ == "__main__":
    unittest.main()
