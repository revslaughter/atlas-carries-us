"""Builds the data format's document from the walk of a C++ project.

`extract` runs the passes in order: it lists the files, parses each unit,
names the entities, writes the containers and symbols, resolves the edges
and the tests, runs the entry-point plugins, and sorts every list.
"""

from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass, field, replace
from typing import Optional

from . import docs as docparse
from . import libclang, plugins, source
from .project import Project, build, is_header, printable, some
from .walk import Decl, Index, Key, Occurrence, Param, Use, Walker, parts_never_read, real_text

#: The adapter's name and version, as `meta` reports them.
NAME, VERSION = "acu-adapter-clang", "0.1.0"

#: The limits of every run, which the output's notes and the help text list.
LIMITS = [
    "The map shows one build configuration: code that the preprocessor removes under the flags of the first unit that reads a file does not appear.",
    "The adapter runs no build, so a header that the build writes is missing, and code that needs it reads wrong or not at all.",
    "A template counts once, as written. A call that depends on a template parameter makes a heuristic edge when one function alone fits, and none otherwise.",
    "A virtual call points at the declared function; the viewer follows overrides edges to the code that can run.",
    "A call through a function pointer, a std::function or another callable object makes no edge. A function that a body names without a call makes a heuristic edge.",
    "Calls in the initializers of variables and data members make no edges, and neither do destructors that run at the end of a scope.",
    "When two source files define one function that a header declares, as for two systems, the symbol points at one of them.",
    "Namespaces, using declarations and namespace aliases make no symbols, and neither does a class that the project only declares.",
    "Plain comments (//) do not count as docs; the adapter reads Doxygen comments only.",
    "The adapter finds tests of GoogleTest, Catch2 and doctest, by their macros.",
]

#: The headers of the C and C++ standard libraries that end in .h, and the
#: ones of POSIX and Windows: they belong to the system, not to a library.
SYSTEM_HEADERS = set(
    "aio arpa assert complex cpio ctype dirent dlfcn elf endian err errno execinfo fcntl features fenv float fmtmsg fnmatch ftw getopt glob "
    "grp iconv ifaddrs inttypes io iso646 langinfo libgen limits linux locale mach malloc math memory monetary mqueue ndbm net netdb netinet nl_types poll "
    "pthread pty pwd regex resolv sched search semaphore setjmp share signal spawn stdalign stdarg stdatomic stdbool stddef stdint stdio stdlib "
    "stdnoreturn string strings stropts sys syslog tar termios tgmath threads time uchar ucontext ulimit unistd utime utmpx wait wchar wctype wordexp "
    "alloca conio cxxabi crtdbg direct intrin process shellapi shlobj shlwapi tchar tlhelp32 versionhelpers windows winbase windef winnt winsock2 winuser "
    "ws2tcpip x86intrin immintrin emmintrin xmmintrin pmmintrin smmintrin tmmintrin nmmintrin cpuid AvailabilityMacros TargetConditionals".split()
)

#: Member names of the standard library's types. An open call of one of them
#: says too little about its object, so it never gets a heuristic edge.
STANDARD_MEMBERS = set(
    "append assign at back base before_begin begin c_str capacity cbegin cend clear close compare contains copy count crbegin crend data detach "
    "emplace emplace_back emplace_front emplace_hint empty end equal_range erase error exchange extract fail fetch_add fetch_sub fill find first flush "
    "front get good has_value imbue index insert insert_or_assign join joinable length load lock lower_bound max_size merge message name notify_all "
    "notify_one open owner_before pop pop_back pop_front push push_back push_front rbegin read release remove remove_if rend replace reserve reset "
    "resize reverse rfind second seekg seekp size sort splice starts_with ends_with store str substr swap tellg tellp top transform try_emplace try_lock "
    "tuple_size type unique unlock upper_bound use_count valid value value_or wait what write".split()
)

#: The neutral kinds of types.
TYPES = {"class", "struct", "enum", "type_alias", "trait"}


def extract(request: dict) -> dict:
    """Reads the project that a protocol-1 request names and returns its document."""
    root = os.path.abspath(request["root"])
    repo_root = os.path.abspath(request.get("repoRoot") or root)
    wanted = [str(e.get("plugin", "")) for e in request.get("entryPoints") or []]
    plugins.check(wanted)
    project = build(repo_root, root, request.get("include") or [], request.get("exclude") or [], request.get("tests") or [], request.get("options") or {})
    walker = Walker(libclang.Lib(), project)
    out = Output(project, walker.run(), walker)
    out.name_entities()
    out.containers()
    out.symbols()
    out.edges()
    out.tests()
    entry_points = []
    if "cpp-main" in wanted:
        entry_points = plugins.cpp_main(out.programs(), project.name)
    return out.document(entry_points)


@dataclass(eq=False)
class Entity:
    """Holds one symbol of the map while the passes run."""

    #: The facts that the walk found.
    decl: Decl
    #: The declaration that other files see: the header's, for a function.
    home: Occurrence
    #: The declaration that the location names: the definition, where one exists.
    main: Occurrence
    #: Every declaration in a mapped file, in path order.
    places: list[Occurrence]
    #: The owning class or enum, for a member.
    owner: Optional["Entity"] = None
    #: True for a member of an instance of the owner, as in `Box<char>::get`.
    through_instance: bool = False
    #: The names of the owners and the entity, such as `Library` and `borrow`.
    names: list[str] = field(default_factory=list)
    #: The namespaces, joined, or `<global>`.
    scope: str = ""
    #: The ID on the map.
    id: str = ""
    #: The defining file, relative to the repository root.
    path: str = ""
    #: The defining file, relative to the adapter's root.
    local: str = ""
    #: The line where the location starts.
    line: int = 0
    #: The doc comment without its markers, or "".
    raw: str = ""


class Output:
    """Collects the document's lists while the passes run."""

    def __init__(self, project: Project, index: Index, walker: Walker) -> None:
        """Prepares empty lists for one project."""
        #: The project that the walk read.
        self.p = project
        #: The facts of the walk.
        self.index = index
        #: The walker, for the text of each file.
        self.w = walker
        #: The files that a mapped file includes. A test that includes a source
        #: file, to reach its internals, makes no header of it.
        self.included = {target for path, targets in index.includes.items() if path in project.mapped for target in targets}
        #: The entities of the map, in path order.
        self.entities: list[Entity] = []
        #: The entity of each declaration that the map shows, by the declaration's identity.
        self.of_decl: dict[int, Entity] = {}
        #: The member functions of each class, by the identity of its entity.
        self.members: dict[int, list[Entity]] = {}
        #: How many members the map leaves out, because their class has no place on it.
        self.lost = 0
        #: The entities by qualified name with `::`, for the names in docs.
        self.names: dict[str, Entity] = {}
        #: The entities by ID.
        self.by_id: dict[str, Entity] = {}
        #: The containers by ID.
        self.cont: dict[str, dict] = {}
        #: The symbol objects.
        self.syms: list[dict] = []
        #: Each edge's first line, count and confidence, by its ends and kind.
        self.edge_map: dict[tuple[str, str, str], list] = {}
        #: The tests that use each symbol, by the symbol's ID.
        self.test_map: dict[str, list[dict]] = {}
        #: How many call sites resolved, and how.
        self.stats = {"map": 0, "outside": 0, "heuristic": 0, "pointer": 0, "open": 0}

    # Entities.

    def name_entities(self) -> None:
        """Picks each entity's places, names it and gives it an ID."""
        typedefs = self._named_records()
        for d in self.index.decls.values():
            places = sorted((o for o in d.occurrences if o.path in self.p.mapped), key=place)
            if not places or d.unnamed or id(d) in typedefs:
                continue
            defined = [o for o in places if o.definition]
            if d.kind in {"class", "struct"} and not defined:
                continue
            home = self._home(d, places, defined)
            main = self._main(home, defined)
            self.of_decl[id(d)] = Entity(decl=d, home=home, main=main, places=places)
        # A typedef that only names a record leads to the record.
        for typedef, record in typedefs.items():
            if id(record) in self.of_decl:
                self.of_decl[typedef] = self.of_decl[id(record)]
        listed = {id(e): e for e in self.of_decl.values()}
        shown = set(self.of_decl)
        # A member that leaves the map takes its own members along, so the
        # search for owners repeats until every owner stays.
        while lost := {k for k, e in listed.items() if self._set_owner(e, shown)}:
            self.lost += len(lost)
            listed = {k: e for k, e in listed.items() if k not in lost}
            self.of_decl = {k: e for k, e in self.of_decl.items() if id(e) not in lost}
        self.entities = sorted(listed.values(), key=lambda e: (*place(e.home), e.decl.name, e.decl.lkind))
        self._set_ids()

    def _named_records(self) -> dict[int, Decl]:
        """Finds each typedef that only names a record, as C writes `typedef struct Tag { ... } Tag;`."""
        out: dict[int, Decl] = {}
        for d in self.index.decls.values():
            if d.lkind != "typedef" or d.type is None:
                continue
            for keys in d.type[1] or []:
                r = self.index.first(keys)
                if r is not None and r is not d and r.name == d.name and r.scope == d.scope and r.kind in {"class", "struct", "enum"}:
                    out[id(d)] = r
        return out

    def _home(self, d: Decl, places: list[Occurrence], defined: list[Occurrence]) -> Occurrence:
        """Picks the declaration that other files see.

        A class lives where the project defines it. Anything else lives in
        the header that declares it, and among several headers in the one
        with the name of the defining file.
        """
        if d.kind in {"class", "struct", "enum"} and defined:
            return defined[0]
        headers = [o for o in places if not self._is_source(o.path)]
        if not headers:
            return defined[0] if defined else places[0]
        stems = {stem(o.path) for o in defined}
        return next((o for o in headers if stem(o.path) in stems), next((o for o in headers if o.definition), headers[0]))

    def _main(self, home: Occurrence, defined: list[Occurrence]) -> Occurrence:
        """Picks the declaration that the location names: the definition, where one exists."""
        if home.definition or not defined:
            return home
        return next((o for o in defined if stem(o.path) == stem(home.path)), defined[0])

    def _is_source(self, path: str) -> bool:
        """Reports whether a file is a unit of its own, which no other file includes."""
        return not is_header(path) and path not in self.included

    def _set_owner(self, e: Entity, shown: set[int]) -> bool:
        """Finds the class or enum that owns a member; returns True when the member has no place on the map.

        A member of a class without a name belongs to the class around it, as
        C++ itself reads it. A member of a template's instance belongs to the
        template. A class that never had a place among the `shown` ones, such
        as one of a header outside the root, leaves its members to their file;
        their IDs keep its name.
        """
        d = e.decl
        for _ in range(16):
            above = self.index.find(d.owner)
            e.through_instance = above is None and d.of_instance
            if above is None:
                above = self.index.first(d.patterns)
            if above is None:
                return False
            if not above.unnamed:
                e.owner = self.of_decl.get(id(above))
                return e.owner is None and id(above) in shown
            if not above.member:
                # An unnamed enum at namespace level leaves its constants to
                # the namespace; an unnamed class keeps its members.
                return above.kind != "enum"
            d = above
        return True

    def _names_of(self, e: Entity) -> list[str]:
        """Returns the names of the classes around an entity, outer first, and its own.

        The map's own classes give their names as their symbols have them.
        Clang gives the others, and those of a template's instance.
        """
        if e.owner is None or e.through_instance:
            return [*e.decl.around, e.decl.name]
        return [*self._names_of(e.owner), e.decl.name]

    def _set_ids(self) -> None:
        """Gives each entity its ID; a second declaration of one name gains its place."""
        taken: set[str] = set()
        for e in self.entities:
            e.names = self._names_of(e)
            e.scope = "::".join(e.decl.scope) or "<global>"
            e.path = self.p.rel(e.main.path)
            e.local = self.p.local(e.main.path)
            e.line = e.main.line
            new = f"cpp:{e.scope}#{'.'.join(e.names)}"
            if new in taken:
                new += f"@{self.p.rel(e.home.path)}:{e.home.line}"
            if new in taken:
                # One line may hold two overloads, and one macro may write both.
                new += f":{e.home.column}"
            n = 2
            unique = new
            while unique in taken:
                unique = f"{new}:{n}"
                n += 1
            taken.add(unique)
            e.id = unique
            self.by_id[unique] = e
            if e.owner is not None and e.decl.kind == "method" and not e.through_instance:
                self.members.setdefault(id(e.owner), []).append(e)
            scoped = "::".join(e.decl.scope + e.names)
            self.names.setdefault(scoped, e)

    def entity(self, keys: list[Key]) -> Optional[Entity]:
        """Returns the entity of the map that a list of keys names, if any."""
        for key in keys:
            d = self.index.find(key)
            if d is not None and id(d) in self.of_decl:
                return self.of_decl[id(d)]
        return None

    def exported(self, e: Entity) -> bool:
        """Reports whether code outside the unit may use an entity.

        Another file can use a name only when a header declares it, and a
        member only when its class lets it.
        """
        d = e.decl
        if d.internal and d.kind != "constant" or d.access == "private":
            return False
        if "<anonymous>" in d.scope:
            return False
        if e.owner is not None:
            return self.exported(e.owner)
        return d.public_outside or not self._is_source(e.home.path)

    # Containers.

    def containers(self) -> None:
        """Writes the project, one unit per folder, and one file container per file."""
        project_id = "cpp:proj:" + self.p.name
        self.cont[project_id] = {"id": project_id, "kind": "package", "languageKind": "project", "name": self.p.name, "path": self.p.prefix, "language": "cpp"}
        for path in sorted(self.p.mapped):
            rel, folder = self.p.rel(path), posixpath.dirname(self.p.local(path))
            unit = self.unit_of(path)
            if unit not in self.cont:
                self.cont[unit] = {
                    "id": unit,
                    "kind": "directory",
                    "languageKind": "folder",
                    "name": folder or self.p.name,
                    "path": posixpath.dirname(rel) or ".",
                    "parent": project_id,
                    "language": "cpp",
                    "unit": True,
                }
            self.cont["cpp:file:" + rel] = {
                "id": "cpp:file:" + rel,
                "kind": "file",
                "languageKind": "header" if is_header(path) else "file" if not self._is_source(path) else "source file",
                "name": posixpath.basename(rel),
                "path": rel,
                "parent": unit,
                "language": "cpp",
            }
            self._place_docs(path, project_id, unit, "cpp:file:" + rel)
        for unit, names in self._outside().items():
            self.cont[unit]["externalImports"] = sorted(names)

    def unit_of(self, path: str) -> str:
        """Returns the ID of the folder that holds a file."""
        return "cpp:dir:" + (posixpath.dirname(self.p.rel(path)) or ".")

    def _place_docs(self, path: str, project_id: str, unit: str, file_id: str) -> None:
        """Gives a file, its folder and the project the docs that name them."""
        for comment in source.doc_comments(self.w.text(path)):
            if not re.search(r"[\\@](file|dir|mainpage)\b", comment):
                continue
            raw = docparse.strip_markers(real_text(comment))
            names = docparse.places(raw)
            for name, target in [("file", file_id), ("dir", unit), ("mainpage", project_id)]:
                if name not in names:
                    continue
                wanted = names[name].strip('"')
                own = self.cont[target]["path"]
                if name != "mainpage" and wanted and not ("/" + own).endswith("/" + wanted.strip("/")):
                    continue  # The comment names another file or folder.
                if "doc" not in self.cont[target]:
                    self.cont[target]["doc"] = docparse.parse(raw, self.resolver([]))
                break

    def _outside(self) -> dict[str, set[str]]:
        """Returns the outside libraries that each unit includes, without the system's own headers."""
        out: dict[str, set[str]] = {}
        for path, spellings in self.index.outside.items():
            if path not in self.p.mapped:
                continue
            for spelled in spellings:
                first = re.split(r"[/\\]", spelled)[0]
                # A relative or an absolute path names a place, not a library.
                if first in {"", ".", ".."} or first.endswith(":"):
                    continue
                bare = first[:-2] if first.endswith(".h") else first
                # The C++ library's headers have no extension.
                if bare in SYSTEM_HEADERS or (first == spelled and "." not in spelled):
                    continue
                out.setdefault(self.unit_of(path), set()).add(first)
        return out

    # Docs.

    def resolver(self, scopes: list[str]) -> docparse.Resolver:
        """Returns a function that finds the ID of a name that a doc mentions.

        It looks from the inside out, as C++ does: in the class, then in each
        namespace around it, then at global scope.
        """

        def resolve(name: str) -> Optional[str]:
            """Finds one name, or None."""
            name = re.sub(r"\(.*$", "", name.strip()).removeprefix("::").replace("#", "::").strip(":")
            if not name:
                return None
            for n in range(len(scopes), -1, -1):
                e = self.names.get("::".join(scopes[:n] + [name]))
                if e is not None:
                    return e.id
            return None

        return resolve

    def raw_doc(self, e: Entity) -> str:
        """Returns an entity's comment without markers.

        The comment at the header's declaration wins over the one at the
        definition, because the header speaks to the reader who uses it.
        """
        order = {e.home.path: 0, e.main.path: 1}
        for (path, _), comment in sorted(e.decl.comments.items(), key=lambda c: (order.get(c[0][0], 2), c[0])):
            if path in self.p.mapped:
                raw = docparse.strip_markers(comment)
                if docparse.describes_declaration(raw):
                    return raw
        return ""

    def doc_of(self, e: Entity) -> Optional[dict]:
        """Returns an entity's doc, with the text of the one it copies or overrides."""
        at, seen = e, {id(e)}
        for _ in range(64):
            copied = re.fullmatch(r"\s*[\\@]copy(?:doc|brief|details)\s+(\S[^\n]*)\s*", at.raw)
            if copied:
                named = self.resolver(at.decl.scope + at.names[:-1])(copied.group(1))
                above = self.by_id.get(named or "")
            elif at.raw:
                break
            else:
                above = next((b for b in (self.entity(k) for k in at.decl.overrides) if b is not None), None)
            if above is None or id(above) in seen:
                break
            seen.add(id(above))
            at = above
        deprecated = "deprecated" in e.decl.modifiers
        if not at.raw:
            return None
        inside = at.names if at.decl.kind in {"class", "struct"} else at.names[:-1]
        doc = docparse.parse(at.raw, self.resolver(at.decl.scope + inside))
        if at is not e:
            tag = f"Copied from {docparse.link('::'.join(at.names), '::'.join(at.decl.scope + at.names), self.resolver([]))}."
            doc.setdefault("tags", []).append({"name": "inherited", "text": tag})
        if deprecated and "deprecated" not in doc:
            message = next((m.group(1) for a in e.decl.attributes if (m := re.search(r'deprecated\s*\(\s*"((?:\\.|[^"\\])*)"', a))), "")
            doc["deprecated"] = docparse.escape(message)
        return doc

    # Symbols.

    def symbols(self) -> None:
        """Writes one symbol object per entity."""
        for e in self.entities:
            e.raw = self.raw_doc(e)
        for e in self.entities:
            d = e.decl
            out: dict = {
                "id": e.id,
                "kind": d.kind,
                "languageKind": d.lkind,
                "name": d.name,
                "parent": e.owner.id if e.owner is not None else "cpp:file:" + self.p.rel(e.home.path),
                "language": "cpp",
                "exported": self.exported(e),
                "location": {"path": e.path, "line": e.line, "endLine": e.main.end_line},
            }
            doc = self.doc_of(e)
            if doc is not None:
                out["doc"] = doc
            if d.type_params:
                out["typeParams"] = d.type_params
            if d.kind in {"function", "method", "constructor"} or d.lkind == "function-like macro":
                out["signature"] = self.signature(e)
            if d.type is not None:
                out["type"] = with_refs({"text": d.type[0]}, self.refs(d.type[1]))
            if d.kind == "constant" and d.value:
                out["value"] = d.value
            if d.modifiers:
                out["modifiers"] = sorted(d.modifiers)
            if d.attributes:
                out["annotations"] = d.attributes
            outside = sorted({text for keys, text in d.bases if self.entity(keys) is None})
            if outside:
                out["satisfies"] = outside
            self.syms.append(out)

    def refs(self, names: list[list[Key]]) -> list[str]:
        """Returns the IDs of the types of the map that a type names, in the order written."""
        out: list[str] = []
        for keys in names:
            e = self.entity(keys)
            if e is not None and e.id not in out and e.decl.kind in TYPES:
                out.append(e.id)
        return out

    def signature(self, e: Entity) -> dict:
        """Builds a callable's signature from its declaration in the header."""
        d, home = e.decl, e.home
        params = []
        for p in d.params:
            param: dict = with_refs({"name": p.name, "type": p.type}, self.refs(p.refs))
            if p.default:
                param["optional"] = True
                param["default"] = p.default
            if p.pack:
                param["rest"] = True
            params.append(param)
        results = []
        if d.result is not None and d.result[0] not in {"void", ""}:
            results.append(with_refs({"type": d.result[0]}, self.refs(d.result[1])))
        if d.lkind == "function-like macro":
            text = d.name + "(" + ", ".join(p.name for p in d.params) + ")"
        else:
            # Clang ends some declarations early, as in `= default`, so the
            # text goes on to the semicolon.
            stop = home.body if home.body > 0 else home.end
            written = self.w.text(home.path)[home.start : stop if home.body > 0 else stop + 80]
            name_end = home.name_at - home.start
            call = re.match(r"operator\s*\(\s*\)", written[name_end:])
            text = real_text(source.header(written, name_end + (len(call.group(0)) if call else 0), stop - home.start))
            text = re.sub(r"^(\[\[.*?\]\]\s*)+", "", text)
            if not real_text(written[name_end:]).startswith(re.split(r"[<\s]", d.name)[0]):
                # A macro writes the declaration, so its text shows none.
                shown = ", ".join(" ".join(x for x in (p.type, p.name) if x) for p in d.params)
                text = " ".join(x for x in (d.result[0] if d.result else "", f"{d.name}({shown})") if x)
        return {"params": params, "results": results, "text": text}

    # Edges.

    def edge(self, frm: str, to: str, kind: str, line: Optional[int], confidence: str = "exact", count: int = 1) -> None:
        """Records a use; repeats raise its count and keep the first line."""
        if frm == to and kind != "calls":
            return
        e = self.edge_map.get((frm, to, kind))
        if e is None:
            self.edge_map[(frm, to, kind)] = [line, count, confidence]
            return
        e[1] += count
        if line is not None and (e[0] is None or line < e[0]):
            e[0] = line
        if confidence == "exact":
            e[2] = "exact"

    def edges(self) -> None:
        """Resolves calls, type uses, class relations and imports."""
        unique = self._unique_members()
        for e in self.entities:
            d = e.decl
            for keys, _ in d.bases:
                base = self.entity(keys)
                if base is not None:
                    self.edge(e.id, base.id, "extends", e.line)
            for keys in d.overrides:
                above = self.entity(keys)
                if above is not None:
                    self.edge(e.id, above.id, "overrides", e.line)
            for p in d.params:
                for ref in self.refs(p.refs):
                    self.edge(e.id, ref, "param_type", e.line)
            if d.result is not None:
                for ref in self.refs(d.result[1]):
                    self.edge(e.id, ref, "return_type", e.line)
            if d.type is not None and d.kind != "type_alias":
                for ref in self.refs(d.type[1]):
                    self.edge(e.id, ref, "field_type", e.line)
            for o in e.places:
                for use in o.uses:
                    # An edge's line names the file of the location.
                    self._use(e, use, use.line if o.path == e.main.path else None, unique)
        for path, targets in self.index.includes.items():
            if path not in self.p.mapped:
                continue
            for target, count in targets.items():
                if target in self.p.mapped and self.unit_of(target) != self.unit_of(path):
                    self.edge(self.unit_of(path), self.unit_of(target), "imports", None, count=count)

    def _unique_members(self) -> dict[str, Entity]:
        """Maps each member function's name that one class alone declares to that function."""
        seen: dict[str, list[Entity]] = {}
        for e in self.entities:
            if e.decl.kind == "method" and not e.through_instance:
                seen.setdefault(e.decl.name, []).append(e)
        return {n: v[0] for n, v in seen.items() if len(v) == 1 and n not in STANDARD_MEMBERS}

    def _use(self, e: Entity, use: Use, line: Optional[int], unique: dict[str, Entity]) -> None:
        """Turns one use of a function into an edge, where the map holds the function."""
        if use.how in {"call", "value"}:
            target = self.entity(use.targets)
            if use.how == "call":
                # A call that stays without a symbol may still reach the map,
                # as a constructor that the compiler writes does.
                self.stats["map" if target is not None or any(path for _, path in use.targets) else "outside"] += 1
            if target is not None and (target.decl.kind in {"function", "method", "constructor", "macro"}):
                self.edge(e.id, target.id, "calls", line, "exact" if use.how == "call" else "heuristic")
            return
        if use.how == "candidates":
            found: list[Entity] = []
            for keys in use.targets:
                target = self.entity(keys)
                if target is not None and target not in found and takes(target.decl, use.arguments):
                    found.append(target)
            if len(found) == 1:
                self.stats["heuristic"] += 1
                self.edge(e.id, found[0].id, "calls", line, "heuristic")
                return
        if use.how == "name":
            target = self._member_call(use, unique)
            if target is not None:
                self.stats["heuristic"] += 1
                self.edge(e.id, target.id, "calls", line, "heuristic")
                return
        if use.how == "qualified" and e.owner is not None:
            bases = [keys for named, keys in e.owner.decl.base_names if use.qualifier and named == use.qualifier]
            if len(bases) == 1 and bases[0]:
                target = self._member_call(replace(use, targets=bases[0]), unique)
                if target is not None:
                    self.stats["heuristic"] += 1
                    self.edge(e.id, target.id, "calls", line, "heuristic")
                    return
        self.stats["pointer" if use.how == "pointer" else "open"] += 1

    def _member_call(self, use: Use, unique: dict[str, Entity]) -> Optional[Entity]:
        """Finds the member function that an open call such as `cache.get(key)` names.

        With a known class template behind the object, only its members and
        the ones of its bases count. Without one, a name that one class of
        the project alone declares decides.
        """
        if not use.targets:
            only = unique.get(use.name)
            return only if only is not None and takes(only.decl, use.arguments) else None
        at, seen = [self.entity(use.targets)], set()
        while at:
            owner = at.pop(0)
            if owner is None or id(owner) in seen:
                continue
            seen.add(id(owner))
            named = [m for m in self.members.get(id(owner), []) if m.decl.name == use.name]
            if named:
                fits = [m for m in named if takes(m.decl, use.arguments)]
                return fits[0] if len(fits) == 1 else None
            at.extend(self.entity(keys) for keys, _ in owner.decl.bases)
        return None

    # Tests and programs.

    def tests(self) -> None:
        """Records which symbols each test uses."""
        for path, macros in self.index.test_macros.items():
            by_start = {m.start: m for m in macros}
            for fn in self.index.test_fns:
                macro = by_start.get(fn.start) if fn.path == path else None
                if macro is None:
                    continue
                for keys in fn.uses:
                    e = self.entity(keys)
                    if e is None:
                        continue
                    use = {"name": macro.name, "location": {"path": self.p.rel(path), "line": macro.line}}
                    uses = self.test_map.setdefault(e.id, [])
                    if use not in uses:
                        uses.append(use)

    def programs(self) -> list[Entity]:
        """Returns each function that starts a program."""
        return [e for e in self.entities if e.decl.kind == "function" and e.decl.name in plugins.MAIN_NAMES and not e.decl.scope and e.main.definition]

    # Document.

    def notes(self) -> list[str]:
        """Writes the limits of the run and its numbers in plain words."""
        out = list(LIMITS) + self.p.problems
        total = sum(self.stats.values())
        if total:
            s = self.stats
            out.append(
                f"Of {total} call sites, {s['map']} resolved to the project's code, {s['outside']} to outside code, {s['heuristic']} to the one function that fits "
                f"(heuristic), {s['pointer']} go through a variable, and {s['open']} stay open in a template."
            )
        if self.index.unsure:
            out.append(
                f"For {self.index.unsure} use(s) of a class template, the adapter could not tell which partial specialization the compiler takes, "
                "so the map points at the template itself."
            )
        if self.index.errors:
            unit = min(self.index.errors)
            first = self.index.errors[unit]
            where = f"{self._error_file(first.file)}, line {first.line}" if first.file else self.p.local(unit)
            out.append(
                f"Clang reported errors in {len(self.index.errors)} of {self.index.parsed} units, so part of their code may be missing or wrong. "
                f"The first: {where}: {printable(source.without_places(first.message))}"
            )
        if self.lost:
            out.append(f"The map leaves out {self.lost} member(s) whose class has no place on it, such as the fields of `struct {{ int x; }} point;`.")
        never = parts_never_read(self.p, self.index)
        if never:
            out.append("No unit includes " + some(never) + ", so the map shows the file without its symbols.")
        return out

    def _error_file(self, path: str) -> str:
        """Names the file of an error: relative to the root, or by its last part when it sits outside the repository."""
        try:
            if not (self.p.local(path).startswith("../") and self.p.rel(path).startswith("../")):
                return self.p.local(path)
        except ValueError:
            pass  # On Windows, no relative path leads to another drive.
        return printable(os.path.basename(path)) + " (outside the project)"

    def document(self, entry_points: list[dict]) -> dict:
        """Assembles the sorted document."""
        edges = []
        for (frm, to, kind), (line, count, confidence) in self.edge_map.items():
            e = {"from": frm, "to": to, "kind": kind, "confidence": confidence}
            if line is not None:
                e["line"] = line
            if count > 1:
                e["count"] = count
            edges.append(e)
        edges.sort(key=lambda e: (e["from"], e["kind"], e.get("line", 0), e["to"]))
        doc: dict = {
            "version": 1,
            "meta": {
                "schemaVersion": 1,
                "tool": {"name": NAME, "version": VERSION},
                "generated": "",
                "languages": ["cpp"],
                "adapters": [{"name": "clang", "version": VERSION, "language": "cpp", "root": self.p.prefix, "notes": self.notes()}],
            },
            "containers": [self.cont[k] for k in sorted(self.cont)],
            "symbols": sorted(self.syms, key=lambda s: (s["location"]["path"], s["location"]["line"], s["id"])),
            "edges": edges,
        }
        if entry_points:
            doc["entryPoints"] = sorted(entry_points, key=lambda e: e["id"])
        if self.test_map:
            doc["tests"] = {k: sorted(v, key=lambda t: (t["location"]["path"], t["location"]["line"], t["name"])) for k, v in sorted(self.test_map.items())}
        return doc


def place(o: Occurrence) -> tuple[str, int, int]:
    """Orders declarations by file, line and column."""
    return (o.path, o.line, o.column)


def stem(path: str) -> str:
    """Returns a file's name without its extension."""
    return os.path.splitext(os.path.basename(path))[0]


def with_refs(out: dict, refs: list[str]) -> dict:
    """Adds the IDs that a type names, when it names any."""
    if refs:
        out["refs"] = refs
    return out


def required(params: list[Param]) -> int:
    """Counts the parameters that every call must fill."""
    return sum(1 for p in params if not p.default and not p.pack)


def takes(d: Decl, arguments: int) -> bool:
    """Reports whether a function accepts a number of arguments."""
    if arguments < 0:
        return True
    if arguments < required(d.params):
        return False
    return d.variadic or any(p.pack for p in d.params) or arguments <= len(d.params)
