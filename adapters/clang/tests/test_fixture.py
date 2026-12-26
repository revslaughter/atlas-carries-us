"""Runs the adapter on the invented fixture: golden file, schema and named facts.

Rewrite the golden file after a deliberate change with
``UPDATE_GOLDEN=1 python3 -m unittest discover -s adapters/clang/tests``,
then read the diff.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ADAPTER = os.path.dirname(HERE)
sys.path.insert(0, ADAPTER)
sys.path.insert(0, HERE)

from acu_adapter_clang.extract import extract  # noqa: E402
from schema_check import validate  # noqa: E402

FIXTURE = os.path.join(ADAPTER, "testdata", "fixture")
GOLDEN = os.path.join(ADAPTER, "testdata", "golden", "fixture.json")
SCHEMA = os.path.join(ADAPTER, "..", "..", "schema", "atlas.schema.json")


def run_fixture() -> dict:
    """Maps the fixture with every plugin, as acu would ask."""
    request = {
        "protocol": 1,
        "repoRoot": FIXTURE,
        "root": FIXTURE,
        "include": [],
        "exclude": [],
        "tests": [],
        "options": {},
        "entryPoints": [{"plugin": "cpp-main"}],
    }
    return extract(request)


DOC = run_fixture()


def text(doc: dict) -> str:
    """Writes a document as the golden file holds it."""
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


class Golden(unittest.TestCase):
    """Compares the output with the golden file, byte for byte."""

    def test_output_matches_the_golden_file(self) -> None:
        """The fixture's map equals testdata/golden/fixture.json."""
        got = text(DOC)
        if os.environ.get("UPDATE_GOLDEN"):
            os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
            with open(GOLDEN, "w", encoding="utf-8") as f:
                f.write(got)
        with open(GOLDEN, encoding="utf-8") as f:
            want = f.read()
        self.assertEqual(want, got, "the output differs from the golden file; run with UPDATE_GOLDEN=1 after a deliberate change")

    def test_two_runs_give_the_same_bytes(self) -> None:
        """The output stays the same across runs."""
        self.assertEqual(text(DOC), text(run_fixture()))


class Schema(unittest.TestCase):
    """Validates the output against schema/atlas.schema.json."""

    def test_output_follows_the_schema(self) -> None:
        """Every field has the shape that the schema asks for."""
        with open(SCHEMA, encoding="utf-8") as f:
            schema = json.load(f)
        doc = dict(DOC)
        doc["meta"] = dict(doc["meta"], generated="2000-01-01T00:00:00Z")
        self.assertEqual([], validate(doc, schema, schema))

    def test_ids_differ(self) -> None:
        """No two containers, symbols or entry points share an ID."""
        ids = [c["id"] for c in DOC["containers"]] + [s["id"] for s in DOC["symbols"]] + [e["id"] for e in DOC["entryPoints"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_references_point_at_known_ids(self) -> None:
        """Every edge, parent, test and handler names a container or symbol of the map."""
        known = {c["id"] for c in DOC["containers"]} | {s["id"] for s in DOC["symbols"]}
        for e in DOC["edges"]:
            self.assertIn(e["from"], known)
            self.assertIn(e["to"], known)
        for s in DOC["symbols"]:
            self.assertIn(s["parent"], known)
        for e in DOC["entryPoints"]:
            self.assertIn(e["handler"], known)
        for key in DOC["tests"]:
            self.assertIn(key, known)

    def test_lists_come_sorted(self) -> None:
        """Containers, symbols, edges, entry points and tests follow one order."""
        self.assertEqual(DOC["containers"], sorted(DOC["containers"], key=lambda c: c["id"]))
        self.assertEqual(DOC["symbols"], sorted(DOC["symbols"], key=lambda s: (s["location"]["path"], s["location"]["line"], s["id"])))
        self.assertEqual(DOC["edges"], sorted(DOC["edges"], key=lambda e: (e["from"], e["kind"], e.get("line", 0), e["to"])))
        self.assertEqual(DOC["entryPoints"], sorted(DOC["entryPoints"], key=lambda e: e["id"]))
        self.assertEqual(list(DOC["tests"]), sorted(DOC["tests"]))

    def test_each_edge_line_sits_inside_its_source_symbol(self) -> None:
        """A call's line names a line of the calling function, in the file of its location."""
        at = {s["id"]: s["location"] for s in DOC["symbols"]}
        for e in DOC["edges"]:
            if e["kind"] == "calls" and "line" in e:
                self.assertLessEqual(at[e["from"]]["line"], e["line"], e)
                self.assertGreaterEqual(at[e["from"]]["endLine"], e["line"], e)


L = "cpp:lending#"


def edges(kind: str, frm: str) -> dict[str, str]:
    """Returns the targets of one symbol's edges of a kind, with their confidence."""
    return {e["to"]: e["confidence"] for e in DOC["edges"] if e["kind"] == kind and e["from"] == frm}


def symbol(sym_id: str) -> dict:
    """Returns the symbol with this ID."""
    return next(s for s in DOC["symbols"] if s["id"] == sym_id)


def container(cont_id: str) -> dict:
    """Returns the container with this ID."""
    return next(c for c in DOC["containers"] if c["id"] == cont_id)


class Facts(unittest.TestCase):
    """Named facts that must hold; each failure reads as a sentence."""

    def test_a_virtual_call_points_at_the_abstract_function(self) -> None:
        """Library.find calls Store.find through the abstract class."""
        self.assertEqual(edges("calls", L + "Library.find").get(L + "Store.find"), "exact")

    def test_memory_store_extends_and_overrides(self) -> None:
        """MemoryStore extends Store, and its find overrides Store.find."""
        self.assertIn(L + "Store", edges("extends", L + "MemoryStore"))
        self.assertIn(L + "Store.find", edges("overrides", L + "MemoryStore.find"))

    def test_a_header_and_its_source_make_one_symbol(self) -> None:
        """Library.borrow belongs to its class in the header, and its location names the source file."""
        borrow = symbol(L + "Library.borrow")
        self.assertEqual(borrow["parent"], L + "Library")
        self.assertEqual(borrow["location"]["path"], "src/library.cc")
        self.assertEqual(symbol(L + "describe")["parent"], "cpp:file:include/lending/book.h")
        self.assertEqual(borrow["doc"]["summary"], "Lends a book to a member.")

    def test_a_template_argument_of_a_base_is_no_base(self) -> None:
        """Catalogue derives from std::vector<Book>, so it extends nothing of the project."""
        self.assertEqual(edges("extends", L + "Catalogue"), {})
        self.assertEqual(symbol(L + "Catalogue")["satisfies"], ["std::vector<Book>"])

    def test_a_callback_gives_a_heuristic_call(self) -> None:
        """fiction_of hands is_fiction to search and calls it never by itself."""
        calls = edges("calls", L + "fiction_of")
        self.assertEqual(calls[L + "is_fiction"], "heuristic")
        self.assertEqual(calls[L + "Catalogue.search"], "exact")

    def test_an_open_call_in_a_template_gives_a_heuristic_call(self) -> None:
        """label calls number_of and ShelfMark.shelf_mark, though both wait for T."""
        self.assertEqual(edges("calls", L + "label"), {L + "number_of": "heuristic", L + "ShelfMark.shelf_mark": "heuristic"})

    def test_a_call_of_a_template_instance_points_at_the_template(self) -> None:
        """Library.borrow calls Cache.put, not an instance for Book."""
        self.assertEqual(edges("calls", L + "Library.borrow").get(L + "Cache.put"), "exact")

    def test_code_that_the_preprocessor_removes_stays_out(self) -> None:
        """LENDING_WITH_AUDIT removes the call of audit_skipped, so no symbol bears the name."""
        self.assertFalse([s for s in DOC["symbols"] if "audit" in s["name"]])

    def test_overloads_gain_their_place(self) -> None:
        """The second describe takes the header's line, and two overloads on one line stay apart."""
        self.assertEqual(symbol(L + "describe@include/lending/book.h:78")["signature"]["params"][1]["name"], "prefix")
        self.assertEqual(len([s for s in DOC["symbols"] if s["name"] == "half"]), 2)

    def test_an_inline_namespace_stays_out_of_the_id(self) -> None:
        """Catalogue sits in the inline namespace v2, which its ID leaves out."""
        self.assertTrue(symbol(L + "Catalogue")["exported"])
        self.assertFalse([s for s in DOC["symbols"] if "v2" in s["id"]])

    def test_specializations_make_symbols_of_their_own(self) -> None:
        """ItemName has a full and a partial specialization."""
        self.assertEqual(symbol(L + "ItemName<Book>")["languageKind"], "explicit specialization")
        self.assertEqual(symbol(L + "ItemName<std::vector<T>>")["languageKind"], "partial specialization")

    def test_members_of_an_unnamed_union_belong_to_the_class(self) -> None:
        """Entry owns shelf and note, which sit in a union without a name."""
        self.assertEqual(symbol(L + "Entry.shelf")["parent"], L + "Entry")

    def test_kinds_and_words(self) -> None:
        """Each construct takes its neutral kind and the word of the language."""
        want = {
            "Numbered": ("trait", "concept"),
            "kShelvesFor": ("constant", "variable template"),
            "BookId": ("type_alias", "type alias"),
            "MemberId": ("type_alias", "typedef"),
            "CacheOf": ("type_alias", "alias template"),
            "Genre": ("enum", "enum class"),
            "Tag": ("struct", "union"),
            "Library.operator bool": ("method", "conversion operator"),
            "Catalogue.operator List*": ("method", "conversion operator"),
            "Store.~Store": ("method", "destructor"),
            "loans_made": ("variable", "variable"),
        }
        for name, (kind, word) in want.items():
            with self.subTest(name=name):
                s = symbol(L + name)
                self.assertEqual((s["kind"], s["languageKind"]), (kind, word))

    def test_exported_follows_linkage_header_and_access(self) -> None:
        """A name in a header counts as exported; static, private and unnamed-namespace names do not."""
        for name, want in {"describe": True, "Library.store_": False, "may_borrow": False, "count_marks": False}.items():
            with self.subTest(name=name):
                self.assertEqual(symbol(L + name)["exported"], want)
        self.assertFalse(symbol("cpp:lending::<anonymous>#quoted")["exported"])

    def test_docs_read_doxygen_commands(self) -> None:
        """Library.borrow holds its parameters, result, exception and version."""
        doc = symbol(L + "Library.borrow")["doc"]
        self.assertEqual(doc["params"], {"id": "the book's catalogue number", "member": "the member's card number"})
        self.assertEqual(doc["returns"], "the loan")
        self.assertEqual(doc["throws"], [{"type": "Library::Refusal", "text": "when the rules forbid the loan"}])
        self.assertEqual(doc["since"], "1.0")
        self.assertEqual([b["type"] for b in doc["description"]], ["paragraph", "list"])

    def test_docs_link_to_symbols(self) -> None:
        """Catalogue's doc links to search, visit and Library."""
        paragraph = symbol(L + "Catalogue")["doc"]["description"][1]["text"]
        for target in ["Catalogue.search", "Catalogue.visit", "Library"]:
            self.assertIn(f"](sym:{L}{target})", paragraph)

    def test_docs_pass_to_overrides_and_copies(self) -> None:
        """MemoryStore.find takes the doc of Store.find, and the second search the doc of the first."""
        for name, source in {"MemoryStore.find": "Store.find", "Catalogue.search@include/lending/catalogue.h:92": "Catalogue.search"}.items():
            with self.subTest(name=name):
                doc = symbol(L + name)["doc"]
                self.assertEqual(doc["summary"], symbol(L + source)["doc"]["summary"])
                self.assertIn(source.replace(".", "::"), doc["tags"][-1]["text"])

    def test_places_take_their_docs(self) -> None:
        """The project, a folder and a file each hold the comment that names them."""
        self.assertIn("invented library", container("cpp:proj:lending")["doc"]["summary"])
        self.assertEqual(container("cpp:dir:include/lending")["doc"]["summary"], "The public headers of the lending library.")
        self.assertIn("vocabulary", container("cpp:file:include/lending/book.h")["doc"]["summary"])

    def test_each_program_makes_an_entry_point(self) -> None:
        """lendctl takes the name of its file, and report the name of its folder."""
        handlers = {e["name"]: e["handler"] for e in DOC["entryPoints"]}
        self.assertEqual(handlers, {"lendctl": "cpp:<global>#main", "report": "cpp:<global>#main@tools/report/main.cc:14"})

    def test_tests_of_each_framework_count(self) -> None:
        """GoogleTest, Catch2 and doctest record what their tests use, without the framework installed."""
        names = {t["name"] for uses in DOC["tests"].values() for t in uses}
        self.assertEqual(
            names,
            {
                "CacheTest.StartsEmpty",
                "Library.BorrowsABook",
                "LibraryTest.CountsOpenLoans",
                "Scenario: a reader searches the catalogue",
                "a cache returns its fallback",
                "a memory store finds what it saves",
            },
        )
        self.assertIn("LibraryTest.CountsOpenLoans", {t["name"] for t in DOC["tests"][L + "Library.borrow"]})

    def test_the_fixture_parses_without_errors(self) -> None:
        """No unit of the fixture reports an error, so the facts above rest on whole code."""
        self.assertFalse([n for n in DOC["meta"]["adapters"][0]["notes"] if "reported errors" in n])


class Command(unittest.TestCase):
    """Runs the adapter as a program, as acu does."""

    def run_adapter(self, given: str, cwd: str | None = None) -> subprocess.CompletedProcess[str]:
        """Runs the manifest's command in a folder, with a text on standard input."""
        with open(os.path.join(ADAPTER, "acu-adapter.json"), encoding="utf-8") as f:
            command = json.load(f)["dev"]["command"]
        self.assertEqual(command[0], "python3")
        env = dict(os.environ, PYTHONPATH=ADAPTER)
        return subprocess.run([sys.executable, *command[1:]], input=given, capture_output=True, text=True, env=env, cwd=cwd)

    def test_no_file_of_the_project_runs(self) -> None:
        """Modules and programs in the current folder, which may hold the code under analysis, never run."""
        with tempfile.TemporaryDirectory() as folder:
            ran = os.path.join(folder, "ran")
            for name in ["json", "argparse", "ctypes", "acu_adapter_clang"]:
                with open(os.path.join(folder, name + ".py"), "w", encoding="utf-8") as f:
                    f.write(f"open({ran!r}, 'w').close()\n")
            for name in ["llvm-config", "clang"]:
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write(f"#!/bin/sh\ntouch '{ran}'\n")
                os.chmod(os.path.join(folder, name), 0o755)
            with open(os.path.join(folder, "a.cc"), "w", encoding="utf-8") as f:
                f.write("int f();\n")
            with mock.patch.dict(os.environ, PATH=os.pathsep.join([".", os.environ["PATH"]])):
                out = self.run_adapter(json.dumps({"protocol": 1, "root": folder, "repoRoot": folder}), cwd=folder)
            self.assertFalse(os.path.exists(ran))
            self.assertEqual((out.returncode, out.stderr), (0, ""))
            self.assertEqual([s["name"] for s in json.loads(out.stdout)["symbols"]], ["f"])

    def test_an_unknown_plugin_fails_with_the_known_names(self) -> None:
        """A request for an unknown plugin fails and names the known one."""
        out = self.run_adapter(json.dumps({"protocol": 1, "root": FIXTURE, "repoRoot": FIXTURE, "entryPoints": [{"plugin": "rails"}]}))
        self.assertEqual(out.returncode, 2)
        self.assertIn("acu-adapter-clang: the entry-point plugin 'rails' does not exist", out.stderr)
        self.assertIn("cpp-main", out.stderr)

    def test_a_bad_request_fails_with_a_reason(self) -> None:
        """Text that holds no JSON, another protocol and a missing root each say what went wrong."""
        for given, reason in [("{", "no JSON request"), ('{"protocol": 2}', "protocol 1 only"), ('{"protocol": 1, "root": "/no/such"}', "is no folder")]:
            with self.subTest(given=given):
                out = self.run_adapter(given)
                self.assertEqual((out.returncode, out.stdout), (2, ""))
                self.assertIn(reason, out.stderr)


if __name__ == "__main__":
    unittest.main()
