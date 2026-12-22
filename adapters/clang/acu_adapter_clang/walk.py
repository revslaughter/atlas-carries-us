"""Walks each translation unit with libclang and records what the project declares and uses.

The walker visits only cursors that sit in the project's own files; it skips
the system headers and every other file outside the root. It never visits
template instantiations: a template counts once, as written. A declaration
that two units both see counts once, as the first unit sees it. Facts
travel by USR, Clang's key for one entity across files, so a header's
declaration and a source file's definition meet in one `Decl`.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Optional

from . import libclang as L
from .project import Project, is_header

#: Cursor kinds of class-like declarations.
RECORDS = {L.STRUCT_DECL, L.UNION_DECL, L.CLASS_DECL, L.CLASS_TEMPLATE, L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION}

#: Cursor kinds of declarations that run code.
CALLABLES = {L.FUNCTION_DECL, L.CXX_METHOD, L.CONSTRUCTOR, L.DESTRUCTOR, L.CONVERSION_FUNCTION, L.FUNCTION_TEMPLATE}

#: Cursor kinds of declarations that become symbols.
DECLS = RECORDS | CALLABLES | {
    L.ENUM_DECL,
    L.ENUM_CONSTANT_DECL,
    L.FIELD_DECL,
    L.VAR_DECL,
    L.TYPEDEF_DECL,
    L.TYPE_ALIAS_DECL,
    L.TYPE_ALIAS_TEMPLATE_DECL,
    L.CONCEPT_DECL,
}

#: Cursor kinds that name a type as written.
TYPE_REFS = {L.TYPE_REF, L.TEMPLATE_REF}

#: Cursor kinds that use a declaration inside a body.
USES = {L.DECL_REF_EXPR, L.MEMBER_REF_EXPR, L.TYPE_REF, L.TEMPLATE_REF, L.MEMBER_REF, L.CALL_EXPR}

#: Cursor kinds of template parameters.
TEMPLATE_PARAMS = {L.TEMPLATE_TYPE_PARAMETER, L.NON_TYPE_TEMPLATE_PARAMETER, L.TEMPLATE_TEMPLATE_PARAMETER}

#: Macros that open a test: GoogleTest, Catch2 and doctest.
TEST_MACROS = {
    "TEST",
    "TEST_F",
    "TEST_P",
    "TYPED_TEST",
    "TYPED_TEST_P",
    "TEST_CASE",
    "TEST_CASE_METHOD",
    "TEST_CASE_FIXTURE",
    "TEMPLATE_TEST_CASE",
    "SCENARIO",
    "DOCTEST_TEST_CASE",
    "DOCTEST_TEST_CASE_FIXTURE",
}


@dataclass
class Occurrence:
    """Records one declaration of an entity: where it sits, and whether it defines it."""

    #: The absolute path of the file.
    path: str
    #: The first line, where the declaration starts.
    line: int
    #: The last line.
    end_line: int
    #: True when this declaration defines the entity.
    definition: bool
    #: The offset of the declaration's start in the file.
    start: int
    #: The offset of the declaration's end in the file.
    end: int
    #: The offset of a body's start, or -1.
    body: int = -1


@dataclass
class Param:
    """Records one parameter: its name, its type as written and the types it names."""

    #: The parameter's name, or "".
    name: str
    #: The type as written.
    type: str
    #: USRs of the types that the type names.
    refs: list[str]
    #: The default argument as written, or "".
    default: str = ""


@dataclass
class Decl:
    """Holds one entity of the project, merged across its declarations and units."""

    #: Clang's key for the entity.
    usr: str
    #: The cursor kind of its first declaration.
    ckind: int
    #: The declared name; a specialization adds its template arguments.
    name: str
    #: The namespaces around it, outer first; inline namespaces stay out.
    scope: list[str]
    #: The records around it, outer first, for a member.
    owners: list[str]
    #: The USR of the owning record, for a member.
    owner: Optional[str]
    #: Every declaration, in the order the walker met them.
    occurrences: list[Occurrence] = field(default_factory=list)
    #: The doc comment as written, markers included.
    comment: str = ""
    #: Words such as static or virtual.
    modifiers: set[str] = field(default_factory=set)
    #: The language word, decided from the cursor.
    lkind: str = ""
    #: The neutral kind.
    kind: str = ""
    #: The parameters of a callable.
    params: list[Param] = field(default_factory=list)
    #: The result type of a callable, as written, and the types it names.
    result: Optional[tuple[str, list[str]]] = None
    #: The type of a field, variable or alias, and the types it names.
    type: Optional[tuple[str, list[str]]] = None
    #: The template parameters, as written.
    type_params: str = ""
    #: The value of a constant, as written.
    value: str = ""
    #: The USRs of the bases of a record, each with its template's USR.
    bases: list[tuple[str, str]] = field(default_factory=list)
    #: The USRs of the methods that a method overrides.
    overrides: list[str] = field(default_factory=list)
    #: Calls: (callee USR, its template's USR) to [first line, count, confidence].
    calls: dict[tuple[str, str], list] = field(default_factory=dict)
    #: The access: public, protected or private, for a member.
    access: str = ""
    #: True when the entity has internal linkage.
    internal: bool = False
    #: True when a macro takes arguments.
    function_like: bool = False
    #: True when its first declaration sits in a test file.
    in_test: bool = False


@dataclass
class TestFn:
    """Records one function of a test file and the project entities its body uses."""

    #: The absolute path of the test file.
    path: str
    #: The line where the function starts.
    line: int
    #: The function's name.
    name: str
    #: The USRs (with their templates' USRs) that the body uses.
    uses: set[tuple[str, str]] = field(default_factory=set)


@dataclass
class Index:
    """Holds every fact that the walk found, across all units."""

    #: The entities, by USR.
    decls: dict[str, Decl] = field(default_factory=dict)
    #: The files that each file includes: the included path, or "<spelling>" for an outside header.
    includes: dict[str, set[str]] = field(default_factory=dict)
    #: The test macros of each test file: (line, macro, test name).
    test_macros: dict[str, list[tuple[int, str, str]]] = field(default_factory=dict)
    #: The functions of the test files.
    test_fns: list[TestFn] = field(default_factory=list)
    #: The uses of function-like macros: (file, offset, line, macro USR).
    macro_uses: list[tuple[str, int, int, str]] = field(default_factory=list)
    #: The bodies of the project's functions: (file, start, end, USR).
    bodies: list[tuple[str, int, int, str]] = field(default_factory=list)
    #: The files that some unit has read.
    seen_files: set[str] = field(default_factory=set)
    #: Files with compile errors, with the first message.
    errors: dict[str, str] = field(default_factory=dict)
    #: How many units the adapter parsed.
    parsed: int = 0
    #: Call sites: resolved to a declaration, or left to a template's dependent name.
    call_stats: dict[str, int] = field(default_factory=lambda: {"resolved": 0, "overloaded": 0, "unresolved": 0})


class Walker:
    """Walks the translation units of one project into an Index."""

    def __init__(self, lib: L.Lib, project: Project) -> None:
        """Prepares a walk over a project's units."""
        self.lib = lib
        self.p = project
        self.index = Index()
        self.seen: set[tuple[str, int, int]] = set()
        self.files: dict[str, Optional[str]] = {}
        self.texts: dict[str, bytes] = {}
        self.tu = 0
        self.workdir = project.root
        self.parent_cache: dict[str, tuple[list[str], list[str], Optional[str]]] = {}

    # Files.

    def file_of(self, name: str) -> Optional[str]:
        """Returns the absolute path of a file in scope, or None for any other file."""
        if not name:
            return None
        key = name
        if key in self.files:
            return self.files[key]
        path = os.path.normpath(os.path.join(self.workdir, name))
        out = path if self.p.in_scope(path) else None
        if out is None:
            real = os.path.realpath(path)
            out = real if self.p.in_scope(real) else None
        self.files[key] = out
        return out

    def text(self, path: str) -> bytes:
        """Returns a file's bytes, read once."""
        if path not in self.texts:
            try:
                with open(path, "rb") as f:
                    self.texts[path] = f.read()
            except OSError:
                self.texts[path] = b""
        return self.texts[path]

    def source(self, path: str, start: int, end: int) -> str:
        """Returns the text between two offsets of a file, on one line."""
        raw = self.text(path)[start:end].decode("utf-8", "replace")
        return " ".join(raw.split())

    # Units.

    def run(self) -> Index:
        """Parses every unit, then each mapped header that no unit included."""
        index = self.lib.clang_createIndex(0, 0)
        try:
            for unit in self.p.units:
                self.parse(index, unit.path, unit.args)
            for path in sorted(self.p.mapped):
                if path not in self.index.seen_files and is_header(path):
                    args = [a for a in self.p.fallback if a not in ("-x", "c++")]
                    self.parse(index, path, ["-x", "c++-header"] + args)
        finally:
            self.lib.clang_disposeIndex(index)
        return self.index

    def parse(self, index: int, path: str, args: list[str]) -> None:
        """Parses one unit and walks it."""
        self.workdir = next((a[len("-working-directory=") :] for a in args if a.startswith("-working-directory=")), self.p.root)
        self.files = {}
        tu, errors = self.lib.parse(index, path, args)
        self.index.parsed += 1
        rel = self.p.rel(path)
        if errors:
            self.index.errors.setdefault(rel, errors[0])
        if not tu:
            return
        self.tu = tu
        try:
            self.expansions: list[tuple[str, int, int, str, bool]] = []
            root = self.lib.clang_getTranslationUnitCursor(tu)
            for c in self.lib.children(root):
                self.visit(c, [])
            self.place_expansions()
        finally:
            self.lib.clang_disposeTranslationUnit(tu)

    # The walk.

    def visit(self, c: L.Cursor, scope: list[str]) -> None:
        """Visits one cursor at namespace level."""
        k = c.kind
        name, line, _, off = self.lib.location(c)
        path = self.file_of(name)
        if path is None:
            return
        self.index.seen_files.add(path)
        if k == L.INCLUSION_DIRECTIVE:
            self.include(c, path)
            return
        if k == L.MACRO_EXPANSION:
            self.expansion(c, path, line, off)
            return
        if k == L.MACRO_DEFINITION:
            self.macro(c, path, line, off)
            return
        if k == L.NAMESPACE or k == L.LINKAGE_SPEC:
            for child in self.lib.children(c):
                self.visit(child, scope)
            return
        if k in DECLS:
            (_, sline, _, soff), _ = self.lib.extent(c)
            key = (path, soff, k)
            if key in self.seen:
                return
            self.seen.add(key)
            self.decl(c, path)

    def include(self, c: L.Cursor, path: str) -> None:
        """Records one #include of a file in scope."""
        target, system = self.included(c)
        incs = self.index.includes.setdefault(path, set())
        mapped = self.file_of(target) if target else None
        if mapped is not None:
            incs.add(mapped)
        elif target and not system and not os.path.normpath(os.path.join(self.workdir, target)).startswith(self.p.root + os.sep):
            incs.add("<" + self.lib.spelling(c) + ">")

    def included(self, c: L.Cursor) -> tuple[str, bool]:
        """Returns the file that an #include brings in, and whether it sits in a system folder."""
        f = self.lib.clang_getIncludedFile(c)
        if not f:
            return "", False
        name = self.lib.text(self.lib.clang_getFileName(f))
        loc = self.lib.clang_getLocation(self.tu, f, 1, 1)
        return name, bool(self.lib.clang_Location_isInSystemHeader(loc))

    def macro(self, c: L.Cursor, path: str, line: int, off: int) -> None:
        """Records a macro that a file of the project defines; include guards stay out."""
        if self.lib.clang_Cursor_isMacroBuiltin(c):
            return
        key = (path, off, L.MACRO_DEFINITION)
        if key in self.seen:
            return
        self.seen.add(key)
        name = self.lib.spelling(c)
        if is_include_guard(self.text(path), name):
            return
        usr = self.lib.usr(c)
        (_, sline, _, soff), (_, eline, _, eoff) = self.lib.extent(c)
        d = Decl(usr=usr, ckind=L.MACRO_DEFINITION, name=name, scope=[], owners=[], owner=None)
        d.function_like = bool(self.lib.clang_Cursor_isMacroFunctionLike(c))
        d.occurrences.append(Occurrence(path, sline, eline, True, soff, eoff))
        d.in_test = path in self.p.tests
        d.comment = macro_comment(self.text(path), soff)
        d.value = self.source(path, soff, eoff)
        self.index.decls.setdefault(usr, d)

    def expansion(self, c: L.Cursor, path: str, line: int, off: int) -> None:
        """Records a macro's use, for calls and for test names."""
        name = self.lib.spelling(c)
        if path in self.p.tests and name in TEST_MACROS:
            toks = self.lib.tokens(self.tu, c)
            self.index.test_macros.setdefault(path, []).append((line, name, test_name(toks)))
            return
        ref = self.lib.referenced(c)
        if ref is None or not self.lib.clang_Cursor_isMacroFunctionLike(ref):
            return
        rname, _, _, _ = self.lib.location(ref)
        if self.file_of(rname) is None:
            return
        self.expansions.append((path, off, line, self.lib.usr(ref), path in self.p.tests))

    def place_expansions(self) -> None:
        """Gives each macro use in this unit to the function whose body holds it."""
        for path, off, line, usr, _ in self.expansions:
            key = (path, off, -1)
            if key in self.seen:
                continue
            self.seen.add(key)
            self.index.macro_uses.append((path, off, line, usr))

    # Declarations.

    def qualify(self, c: L.Cursor) -> tuple[list[str], list[str], Optional[str]]:
        """Returns the namespaces and records around a declaration, and its owner's USR."""
        parent = self.lib.semantic_parent(c)
        if parent is None or parent.kind == 350:  # The translation unit.
            return [], [], None
        pusr = self.lib.usr(parent)
        if pusr in self.parent_cache:
            ns, recs, _ = self.parent_cache[pusr]
        else:
            ns, recs, _ = self.qualify(parent)
            ns, recs = list(ns), list(recs)
            if parent.kind == L.NAMESPACE:
                if self.lib.clang_Cursor_isAnonymous(parent):
                    ns.append("(anonymous)")
                elif not self.lib.clang_Cursor_isInlineNamespace(parent):
                    ns.append(self.lib.spelling(parent))
            elif parent.kind in RECORDS or parent.kind == L.ENUM_DECL:
                recs.append(self.record_name(parent))
            self.parent_cache[pusr] = (ns, recs, None)
        owner = pusr if parent.kind in RECORDS or parent.kind == L.ENUM_DECL else None
        return ns, recs, owner

    def record_name(self, c: L.Cursor) -> str:
        """Returns a record's name; a specialization keeps its template arguments."""
        if c.kind == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION or (c.kind in RECORDS and self.lib.template_of(c) is not None):
            return " ".join(self.lib.display_name(c).split())
        name = self.lib.spelling(c)
        if not name or self.lib.clang_Cursor_isAnonymous(c):
            return "(anonymous)"
        return name

    def decl(self, c: L.Cursor, path: str) -> Optional[Decl]:
        """Records one declaration and, inside a record, its members."""
        usr = self.lib.usr(c)
        k = c.kind
        if not usr:
            return None
        (_, sline, _, soff), (_, eline, _, eoff) = self.lib.extent(c)
        definition = self.lib.is_definition(c)
        d = self.index.decls.get(usr)
        if d is None:
            scope, owners, owner = self.qualify(c)
            name = self.record_name(c) if k in RECORDS else self.lib.spelling(c)
            d = Decl(usr=usr, ckind=k, name=name, scope=scope, owners=owners, owner=owner)
            d.in_test = path in self.p.tests
            self.index.decls[usr] = d
            self.describe(c, d)
        occ = Occurrence(path, sline, eline, definition, soff, eoff)
        d.occurrences.append(occ)
        if not d.comment:
            d.comment = self.lib.raw_comment(c)
        self.details(c, d, occ, path)
        return d

    def describe(self, c: L.Cursor, d: Decl) -> None:
        """Decides the kind, the language word and the modifiers of a new entity."""
        lib, k = self.lib, c.kind
        access = lib.clang_getCXXAccessSpecifier(c)
        d.access = {L.PUBLIC: "public", L.PROTECTED: "protected", L.PRIVATE: "private"}.get(access, "")
        d.internal = lib.clang_getCursorLinkage(c) in (L.LINKAGE_INTERNAL, L.LINKAGE_UNIQUE_EXTERNAL) or "(anonymous)" in d.scope
        mods = d.modifiers
        if d.owner and d.access:
            mods.add(d.access)
        inner = k
        if k == L.FUNCTION_TEMPLATE or k == L.CLASS_TEMPLATE:
            inner = lib.clang_getTemplateCursorKind(c)
            mods.add("template")
        if k == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
            inner = lib.clang_getTemplateCursorKind(c)
        if inner in (L.STRUCT_DECL, L.UNION_DECL, L.CLASS_DECL) or k in RECORDS:
            word = {L.STRUCT_DECL: "struct", L.UNION_DECL: "union", L.CLASS_DECL: "class"}.get(inner, "class")
            d.kind = "class" if word == "class" else "struct"
            if k == L.CLASS_TEMPLATE:
                d.lkind = word + " template"
            elif k == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
                d.lkind = "partial specialization"
            elif lib.template_of(c) is not None:
                d.lkind = "explicit specialization"
            else:
                d.lkind = word
            if lib.clang_CXXRecord_isAbstract(c):
                mods.add("abstract")
            return
        if k == L.ENUM_DECL:
            d.kind = "enum"
            d.lkind = "enum class" if lib.clang_EnumDecl_isScoped(c) else "enum"
            return
        if k == L.ENUM_CONSTANT_DECL:
            d.kind, d.lkind = "constant", "enumerator"
            return
        if k == L.FIELD_DECL:
            d.kind, d.lkind = "field", "field"
            return
        if k == L.VAR_DECL:
            if d.owner:
                d.kind, d.lkind = "field", "static member"
                mods.add("static")
            elif lib.is_const_type(c):
                d.kind, d.lkind = "constant", "constant"
            else:
                d.kind, d.lkind = "variable", "variable"
            return
        if k == L.TYPEDEF_DECL:
            d.kind, d.lkind = "type_alias", "typedef"
            return
        if k == L.TYPE_ALIAS_DECL:
            d.kind, d.lkind = "type_alias", "type alias"
            return
        if k == L.TYPE_ALIAS_TEMPLATE_DECL:
            d.kind, d.lkind = "type_alias", "alias template"
            mods.add("template")
            return
        if k == L.CONCEPT_DECL:
            d.kind, d.lkind = "trait", "concept"
            mods.add("template")
            return
        # Callables.
        operator = d.name.startswith("operator") and not d.name[8:9].isalnum() and d.name[8:9] != "_"
        template = k == L.FUNCTION_TEMPLATE
        if inner == L.CONSTRUCTOR:
            d.kind, d.lkind = "constructor", "constructor template" if template else "constructor"
        elif inner == L.DESTRUCTOR:
            d.kind, d.lkind = "method", "destructor"
        elif inner == L.CONVERSION_FUNCTION:
            d.kind, d.lkind = "method", "conversion operator"
        elif inner == L.CXX_METHOD or (d.owner and inner == L.FUNCTION_DECL):
            d.kind = "method"
            d.lkind = "operator" if operator else "method template" if template else "method"
        else:
            d.kind = "function"
            d.lkind = "operator" if operator else "function template" if template else "function"
        if inner in (L.CXX_METHOD, L.CONSTRUCTOR, L.DESTRUCTOR, L.CONVERSION_FUNCTION):
            if lib.clang_CXXMethod_isStatic(c):
                mods.add("static")
                if d.lkind == "method":
                    d.lkind = "static method"
            if lib.clang_CXXMethod_isVirtual(c):
                mods.add("virtual")
            if lib.clang_CXXMethod_isPureVirtual(c):
                mods.add("abstract")
            if lib.clang_CXXMethod_isConst(c):
                mods.add("const")
            if lib.clang_CXXMethod_isDefaulted(c):
                mods.add("defaulted")
            if lib.clang_CXXMethod_isDeleted(c):
                mods.add("deleted")
            if lib.clang_CXXMethod_isExplicit(c):
                mods.add("explicit")
        if lib.clang_getCursorExceptionSpecificationType(c) in L.NOTHROW_SPECS:
            mods.add("noexcept")

    def details(self, c: L.Cursor, d: Decl, occ: Occurrence, path: str) -> None:
        """Reads one declaration's children: members, parameters, types, bases and bodies."""
        lib, k = self.lib, c.kind
        kids = lib.children(c)
        for ch in kids:
            if ch.kind == L.CXX_FINAL_ATTR:
                d.modifiers.add("final")
            elif ch.kind == L.CXX_OVERRIDE_ATTR:
                d.modifiers.add("override")
        self.keywords(c, d, path, occ)
        if k in TEMPLATE_KINDS and not d.type_params:
            params = [ch for ch in kids if ch.kind in TEMPLATE_PARAMS]
            if params:
                d.type_params = "<" + ", ".join(self.cursor_text(p, path) for p in params) + ">"
        if k in RECORDS:
            for ch in kids:
                if ch.kind == L.CXX_BASE_SPECIFIER:
                    ref = self.type_of_base(ch)
                    if ref is not None and ref not in d.bases:
                        d.bases.append(ref)
                elif ch.kind in DECLS:
                    cpath = self.file_of(lib.location(ch)[0])
                    if cpath is not None:
                        (_, _, _, soff), _ = lib.extent(ch)
                        key = (cpath, soff, ch.kind)
                        if key not in self.seen:
                            self.seen.add(key)
                            self.decl(ch, cpath)
            return
        if k == L.ENUM_DECL:
            for ch in kids:
                if ch.kind == L.ENUM_CONSTANT_DECL:
                    m = self.decl(ch, path)
                    if m is not None and not m.value:
                        m.value = self.initializer(ch, path)
            return
        if k == L.ENUM_CONSTANT_DECL:
            return
        if k in (L.FIELD_DECL, L.VAR_DECL):
            if d.type is None:
                d.type = (lib.type_spelling(c), self.type_refs(kids, c, path, d))
            if d.kind == "constant" and not d.value:
                d.value = self.initializer(c, path)
            return
        if k in (L.TYPEDEF_DECL, L.TYPE_ALIAS_DECL):
            if d.type is None:
                d.type = (lib.typedef_spelling(c), self.type_refs(kids, c, path, d))
            return
        if k == L.TYPE_ALIAS_TEMPLATE_DECL:
            for ch in kids:
                if ch.kind == L.TYPE_ALIAS_DECL and d.type is None:
                    d.type = (lib.typedef_spelling(ch), self.type_refs(lib.children(ch), ch, path, d))
            return
        if k == L.CONCEPT_DECL:
            return
        # Callables.
        params = [ch for ch in kids if ch.kind == L.PARM_DECL]
        if not d.params or (occ.definition and any(not p.name for p in d.params)):
            d.params = [self.param(p, path) for p in params]
        if d.result is None and d.kind in ("function", "method") and d.lkind != "destructor":
            spelling = lib.result_spelling(c)
            refs = self.type_refs([ch for ch in kids if ch.kind in TYPE_REFS], c, path, d)
            d.result = (spelling, refs)
        if k in (L.CXX_METHOD, L.FUNCTION_TEMPLATE) and not d.overrides:
            d.overrides = [lib.usr(o) for o in lib.overridden(c)]
        if not occ.definition:
            return
        body = [ch for ch in kids if ch.kind not in (L.PARM_DECL, L.TYPE_REF, L.TEMPLATE_REF, L.NAMESPACE_REF) and ch.kind not in TEMPLATE_PARAMS]
        for ch in body:
            if ch.kind == L.COMPOUND_STMT:
                (_, _, _, boff), (_, _, _, beoff) = lib.extent(ch)
                occ.body = boff
                self.index.bodies.append((path, occ.start, beoff, d.usr))
        if d.in_test:
            fn = TestFn(path=path, line=occ.line, name=d.name)
            for ch in body:
                self.uses(ch, fn.uses)
            self.index.test_fns.append(fn)
            return
        for ch in body:
            self.calls(ch, d)

    def keywords(self, c: L.Cursor, d: Decl, path: str, occ: Occurrence) -> None:
        """Adds the words written before a declaration's name: constexpr, inline, extern and more."""
        name_off = self.lib.location(c)[3]
        if name_off <= occ.start:
            return
        head = self.text(path)[occ.start : name_off].decode("utf-8", "replace")
        for word in ("constexpr", "consteval", "constinit", "inline", "explicit", "extern", "mutable", "virtual", "static"):
            if re.search(r"\b" + word + r"\b", head):
                if word == "static" and d.kind not in ("function", "method", "constructor", "field", "variable", "constant"):
                    continue
                d.modifiers.add(word)
        if "[[deprecated" in head or "__attribute__((deprecated" in head:
            d.modifiers.add("deprecated")

    def cursor_text(self, c: L.Cursor, path: str) -> str:
        """Returns a cursor's source text, on one line."""
        (_, _, _, s), (_, _, _, e) = self.lib.extent(c)
        return self.source(path, s, e)

    def initializer(self, c: L.Cursor, path: str) -> str:
        """Returns the value after `=` in a declaration, cut to 80 characters."""
        text = self.cursor_text(c, path)
        m = re.search(r"=\s*(.*)$", text) if "=" in text else None
        if not m:
            m = re.search(r"\{\s*(.*)\}\s*$", text)
        if not m:
            return ""
        value = m.group(1).strip()
        return value if len(value) <= 80 else value[:79] + "…"

    def param(self, p: L.Cursor, path: str) -> Param:
        """Reads one parameter's name, type, the types it names and its default."""
        lib = self.lib
        kids = lib.children(p)
        refs = self.type_refs(kids, p, path, None)
        text = self.cursor_text(p, path)
        default = ""
        m = re.search(r"=\s*(.*)$", text)
        if m and any(ch.kind not in TYPE_REFS and ch.kind != L.NAMESPACE_REF for ch in kids):
            default = m.group(1).strip()
        return Param(name=lib.spelling(p), type=lib.type_spelling(p), refs=refs, default=default)

    def type_refs(self, kids: list[L.Cursor], c: L.Cursor, path: str, d: Optional[Decl]) -> list[str]:
        """Returns the USRs of the types that a declaration's type names, as written.

        A name that qualifies an out-of-line definition, as `Library` in
        `Loan Library::borrow(...)`, names no type of the result.
        """
        out: list[str] = []
        name_off = self.lib.location(c)[3]
        text = self.text(path)
        for ch in kids:
            if ch.kind not in TYPE_REFS:
                continue
            ref = self.lib.referenced(ch)
            if ref is None or ref.kind in TEMPLATE_PARAMS:
                continue
            (_, _, _, s), (_, _, _, e) = self.lib.extent(ch)
            if s < name_off and text[e:name_off].strip().startswith(b"::"):
                continue
            usr = self.lib.usr(ref)
            if usr and usr not in out:
                out.append(usr)
        return out

    def type_of_base(self, c: L.Cursor) -> Optional[tuple[str, str]]:
        """Returns the USR of a base class, and of its template when it has one."""
        for ch in self.lib.children(c):
            if ch.kind in TYPE_REFS:
                ref = self.lib.referenced(ch)
                if ref is not None:
                    return self.usr_pair(ref)
        return None

    def usr_pair(self, ref: L.Cursor) -> tuple[str, str]:
        """Returns the USR of a declaration and of the template it comes from, if any."""
        t = self.lib.template_of(ref)
        return self.lib.usr(ref), (self.lib.usr(t) if t is not None else "")

    def calls(self, c: L.Cursor, d: Decl) -> None:
        """Records each call inside a body, lambdas and local classes included."""
        lib = self.lib
        stack = [c]
        while stack:
            n = stack.pop()
            if n.kind == L.CALL_EXPR:
                ref = lib.referenced(n)
                line = lib.location(n)[1]
                if ref is not None and ref.kind in CALLABLES:
                    self.index.call_stats["resolved"] += 1
                    self.add_call(d, self.usr_pair(ref), line, "exact")
                elif ref is None:
                    overloaded = self.overloaded(n)
                    if overloaded:
                        self.index.call_stats["overloaded"] += 1
                        for cand in overloaded:
                            self.add_call(d, self.usr_pair(cand), line, "heuristic")
                    else:
                        self.index.call_stats["unresolved"] += 1
            kids = lib.children(n)
            stack.extend(reversed(kids))

    def overloaded(self, call: L.Cursor) -> list[L.Cursor]:
        """Returns the candidates of a call whose name depends on a template parameter."""
        for ch in self.lib.children(call):
            if ch.kind == L.OVERLOADED_DECL_REF:
                return self.lib.overloads(ch)
            if ch.kind == 100:  # An unexposed expression around the name.
                for g in self.lib.children(ch):
                    if g.kind == L.OVERLOADED_DECL_REF:
                        return self.lib.overloads(g)
            break
        return []

    def add_call(self, d: Decl, callee: tuple[str, str], line: int, confidence: str) -> None:
        """Counts one call site."""
        entry = d.calls.get(callee)
        if entry is None:
            d.calls[callee] = [line, 1, confidence]
        else:
            entry[0] = min(entry[0], line)
            entry[1] += 1
            if confidence == "exact":
                entry[2] = "exact"

    def uses(self, c: L.Cursor, out: set[tuple[str, str]]) -> None:
        """Records each entity that a test's body names."""
        lib = self.lib
        stack = [c]
        while stack:
            n = stack.pop()
            if n.kind in USES:
                ref = lib.referenced(n)
                if ref is not None:
                    out.add(self.usr_pair(ref))
            stack.extend(lib.children(n))


#: Cursor kinds that carry template parameters.
TEMPLATE_KINDS = {L.FUNCTION_TEMPLATE, L.CLASS_TEMPLATE, L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION, L.TYPE_ALIAS_TEMPLATE_DECL, L.CONCEPT_DECL}


def is_include_guard(text: bytes, name: str) -> bool:
    """Reports whether a macro guards its header: `#ifndef NAME` right before `#define NAME`."""
    pattern = rb"#\s*ifndef\s+" + re.escape(name.encode()) + rb"\s*\n\s*#\s*define\s+" + re.escape(name.encode()) + rb"\s*(\n|$)"
    return re.search(pattern, text) is not None


def macro_comment(text: bytes, offset: int) -> str:
    """Returns the run of doc comments right above a macro's `#define` line."""
    start = text.rfind(b"\n", 0, offset) + 1
    lines = text[:start].decode("utf-8", "replace").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    found: list[str] = []
    while lines:
        line = lines[-1].strip()
        if line.startswith("///") or line.startswith("//!"):
            found.insert(0, line)
            lines.pop()
        elif line.endswith("*/") and found == []:
            block = []
            while lines:
                block.insert(0, lines.pop())
                if block[0].strip().startswith("/**") or block[0].strip().startswith("/*!"):
                    return "\n".join(block).strip()
                if block[0].strip().startswith("/*"):
                    return ""
            return ""
        else:
            break
    return "\n".join(found)


def test_name(tokens: list[tuple[int, str]]) -> str:
    """Builds a test's name from its macro's arguments.

    `TEST(Suite, Name)` gives `Suite.Name`, as GoogleTest's filter writes it;
    `TEST_CASE("text", "[tag]")` gives `text`.
    """
    args: list[str] = []
    depth = 0
    current = ""
    for kind, text in tokens[1:]:
        if text == "(":
            depth += 1
            if depth == 1:
                continue
        elif text == ")":
            depth -= 1
            if depth == 0:
                break
        if depth == 1 and text == ",":
            args.append(current)
            current = ""
            continue
        if depth >= 1:
            current += text
    if current:
        args.append(current)
    strings = [a for a in args if a.startswith('"')]
    if strings:
        return strings[0][1:-1]
    return ".".join(a for a in args[:2] if a)
