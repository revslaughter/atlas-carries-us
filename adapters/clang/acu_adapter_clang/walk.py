"""Walks each translation unit with libclang and records what the project declares and uses.

The walker visits only cursors that sit in the project's own files; it skips
the system headers and every other file outside the root. It never visits
template instantiations: a template counts once, as written. A declaration
that two units both see counts once, as the first unit sees it.

One entity may have several declarations: a header declares a function, and
a source file defines it. Clang names an entity with a USR (Unified Symbol
Resolution), but two programs of one project may each define `main`, and
their USRs agree. So the walker keys each declaration by its USR and its
file, and joins two keys only when one unit sees both.
"""

from __future__ import annotations

import os
import re
from bisect import bisect_right
from dataclasses import dataclass, field, replace
from typing import Iterator, Optional

from . import libclang as L
from . import source
from .project import PART_EXTENSIONS, Project, is_header

#: A declaration's key: its USR and the file that holds it.
Key = tuple[str, str]

#: Cursor kinds of class-like declarations.
RECORDS = {L.STRUCT_DECL, L.UNION_DECL, L.CLASS_DECL, L.CLASS_TEMPLATE, L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION}

#: Cursor kinds of declarations that run code.
CALLABLES = {L.FUNCTION_DECL, L.CXX_METHOD, L.CONSTRUCTOR, L.DESTRUCTOR, L.CONVERSION_FUNCTION, L.FUNCTION_TEMPLATE}

#: Cursor kinds of declarations that become symbols.
DECLS = (
    RECORDS
    | CALLABLES
    | {
        L.ENUM_DECL,
        L.ENUM_CONSTANT_DECL,
        L.FIELD_DECL,
        L.VAR_DECL,
        L.TYPEDEF_DECL,
        L.TYPE_ALIAS_DECL,
        L.TYPE_ALIAS_TEMPLATE_DECL,
        L.CONCEPT_DECL,
    }
)

#: Cursor kinds that name a type as written.
TYPE_REFS = {L.TYPE_REF, L.TEMPLATE_REF}

#: Cursor kinds that use a declaration inside a body.
USES = {L.DECL_REF_EXPR, L.MEMBER_REF_EXPR, L.TYPE_REF, L.TEMPLATE_REF, L.MEMBER_REF, L.CALL_EXPR}

#: Cursor kinds of template parameters.
TEMPLATE_PARAMS = {L.TEMPLATE_TYPE_PARAMETER, L.NON_TYPE_TEMPLATE_PARAMETER, L.TEMPLATE_TEMPLATE_PARAMETER}

#: Cursor kinds that carry template parameters.
TEMPLATE_KINDS = {
    L.FUNCTION_TEMPLATE,
    L.CLASS_TEMPLATE,
    L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION,
    L.TYPE_ALIAS_TEMPLATE_DECL,
    L.CONCEPT_DECL,
}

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

#: The folder of small headers that stand in for a missing test framework.
STUBS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs")


@dataclass
class Use:
    """Records one use of a function inside a body."""

    #: The line of the use.
    line: int
    #: How the body uses it: `call` when Clang resolved the call, `value` when
    #: the body names the function without a call, `candidates` when a
    #: template leaves a set of functions open, `name` when it leaves only a
    #: member's name, `qualified` when a template writes the class in front of
    #: the name, `pointer` for a call through a variable, and `open` when
    #: nothing names the function.
    how: str
    #: The keys of the declarations, best first; for `candidates`, one list
    #: each; for `name`, the keys of the object's class, where Clang knows it.
    targets: list
    #: The number of arguments of an open call.
    arguments: int = -1
    #: The member's name, for `name` and `qualified`.
    name: str = ""
    #: The class in front of the member, for `qualified`: see `named_class`.
    qualifier: Optional[tuple[str, str]] = None


@dataclass
class Occurrence:
    """Records one declaration of an entity: where it sits, and whether it defines it."""

    #: The absolute path of the file.
    path: str
    #: The first line, where the declaration starts.
    line: int
    #: The last line.
    end_line: int
    #: The column of the name.
    column: int
    #: True when this declaration defines the entity.
    definition: bool
    #: The offset of the declaration's start in the file.
    start: int
    #: The offset of the declaration's name.
    name_at: int
    #: The offset of the declaration's end.
    end: int
    #: The offset of the body, or -1.
    body: int = -1
    #: The uses of functions inside the body, in source order.
    uses: list[Use] = field(default_factory=list)


@dataclass
class Param:
    """Records one parameter: its name, its type as written and the types it names."""

    #: The parameter's name, or "".
    name: str
    #: The type as written.
    type: str
    #: The keys of the types that the type names.
    refs: list[list[Key]]
    #: The default argument as written, or "".
    default: str = ""
    #: True for a parameter pack, which takes any number of arguments.
    pack: bool = False


@dataclass
class Decl:
    """Holds one entity of the project, merged across its declarations and units."""

    #: The cursor kind of its first declaration.
    ckind: int
    #: The declared name; a specialization adds its template arguments.
    name: str
    #: The namespaces around it, outer first; inline namespaces stay out.
    scope: list[str]
    #: True for a member: a class or an enum directly holds it.
    member: bool = False
    #: The key of the record or enum that owns a member, when it sits in scope.
    owner: Optional[Key] = None
    #: The names of the classes around it, outer first, with the arguments of a
    #: specialization, as in `Box<int>`. A class without a name stays out.
    around: list[str] = field(default_factory=list)
    #: True when the owner is a specialization or an instance of a template.
    of_instance: bool = False
    #: The keys of the templates that the owner comes from, best first.
    patterns: list[Key] = field(default_factory=list)
    #: True when a header outside the scope declares it, in no private class.
    public_outside: bool = False
    #: Every declaration, in the order the walker met them.
    occurrences: list[Occurrence] = field(default_factory=list)
    #: The doc comments with their markers, by file and offset.
    comments: dict[tuple[str, int], str] = field(default_factory=dict)
    #: Words such as static or virtual.
    modifiers: set[str] = field(default_factory=set)
    #: The language's word for it.
    lkind: str = ""
    #: The neutral kind.
    kind: str = ""
    #: The parameters of a callable.
    params: list[Param] = field(default_factory=list)
    #: True when a callable takes C's `...` after its parameters.
    variadic: bool = False
    #: The result type of a callable, as written, and the types it names.
    result: Optional[tuple[str, list[list[Key]]]] = None
    #: The type of a field, variable or alias, and the types it names.
    type: Optional[tuple[str, list[list[Key]]]] = None
    #: The template parameters, as written.
    type_params: str = ""
    #: The value of a constant, as written.
    value: str = ""
    #: The `[[...]]` attributes, as written.
    attributes: list[str] = field(default_factory=list)
    #: The bases of a record: the keys of each, and its text as written.
    bases: list[tuple[list[Key], str]] = field(default_factory=list)
    #: The class that each base names, as `named_class` gives it, and its keys.
    base_names: list[tuple[Optional[tuple[str, str]], list[Key]]] = field(default_factory=list)
    #: The USR of the template that a partial specialization specializes.
    specializes: str = ""
    #: The arguments of a partial specialization, in canonical spelling.
    pattern_args: tuple[str, ...] = ()
    #: Whether a partial specialization has a constraint, which the text cannot check.
    constrained: bool = False
    #: The methods that a method overrides.
    overrides: list[list[Key]] = field(default_factory=list)
    #: The access: public, protected or private, for a member.
    access: str = ""
    #: True when the name stays inside its translation unit.
    internal: bool = False
    #: True for a class, struct, union or enum without a name.
    unnamed: bool = False

    def absorb(self, other: "Decl") -> None:
        """Adds the facts of another part of the same entity."""
        self.occurrences.extend(other.occurrences)
        self.comments.update(other.comments)
        self.modifiers |= other.modifiers
        self.params = better_params(self.params, other.params)
        self.owner = self.owner or other.owner
        self.patterns = self.patterns or other.patterns
        self.public_outside = self.public_outside or other.public_outside
        self.result = self.result or other.result
        self.type = self.type or other.type
        self.type_params = self.type_params or other.type_params
        self.value = self.value or other.value
        self.attributes += [a for a in other.attributes if a not in self.attributes]
        self.bases = self.bases or other.bases
        self.base_names = self.base_names or other.base_names
        self.constrained = self.constrained or other.constrained
        self.overrides = self.overrides or other.overrides


def better_params(first: list[Param], second: list[Param]) -> list[Param]:
    """Joins the parameters of two declarations: names and defaults may sit in either."""
    if len(first) != len(second):
        return first or second
    return [Param(a.name or b.name, a.type, a.refs or b.refs, a.default or b.default, a.pack) for a, b in zip(first, second)]


@dataclass
class TestFn:
    """Records what one function of a test file uses."""

    #: The absolute path of the test file.
    path: str
    #: The offset where the function, or the macro that writes it, starts.
    start: int
    #: The keys of each declaration that the body names.
    uses: list[list[Key]] = field(default_factory=list)


@dataclass
class TestMacro:
    """Records one test, as its macro opens it."""

    #: The line of the macro.
    line: int
    #: The offset of the macro.
    start: int
    #: The test's name, as the framework's filter writes it.
    name: str


def _narrower(pattern: tuple[str, ...], other: tuple[str, ...]) -> bool:
    """Reports whether one specialization's arguments are more specialized than another's."""
    return source.arguments_fit(other, pattern) is True and source.arguments_fit(pattern, other) is False


class Index:
    """Holds every fact that the walk found, across all units."""

    def __init__(self) -> None:
        """Starts an empty index."""
        #: The entities, by the key that stands for each.
        self.decls: dict[Key, Decl] = {}
        #: The next key toward the one that stands for the entity.
        self._link: dict[Key, Key] = {}
        #: The entities of each USR, filled on the first lookup.
        self._by_usr: Optional[dict[str, list[Decl]]] = None
        #: The mapped or test files that each file includes, with a count.
        self.includes: dict[str, dict[str, int]] = {}
        #: The headers from outside the root that each file includes, as written.
        self.outside: dict[str, set[str]] = {}
        #: The tests of each test file.
        self.test_macros: dict[str, list[TestMacro]] = {}
        #: The functions of the test files.
        self.test_fns: list[TestFn] = []
        #: The uses of function-like macros: (file, offset, line, macro key).
        self.macro_uses: list[tuple[str, int, int, Key]] = []
        #: The bodies of the project's functions in each file: (start, end, occurrence).
        self.bodies: dict[str, list[tuple[int, int, Occurrence]]] = {}
        #: The files that some unit has read.
        self.seen_files: set[str] = set()
        #: The first error of each unit with errors, by the unit's path.
        self.errors: dict[str, L.ClangError] = {}
        #: How many units the adapter parsed.
        self.parsed: int = 0
        #: The classes of a template that a base or an object names with
        #: arguments: the keys to fill, the template's USR and the arguments.
        self.dependent: list[tuple[list[Key], str, tuple[str, ...]]] = []
        #: How many of them left open which partial specialization counts.
        self.unsure: int = 0

    def root_of(self, key: Key) -> Key:
        """Returns the key that stands for a key's entity."""
        top = key
        while top in self._link:
            top = self._link[top]
        while key != top:
            self._link[key], key = top, self._link[key]
        return top

    def join(self, a: Key, b: Key) -> None:
        """Records that two keys name one entity."""
        a, b = self.root_of(a), self.root_of(b)
        if a == b:
            return
        self._link[b] = a
        moved = self.decls.pop(b, None)
        if moved is not None:
            if a in self.decls:
                self.decls[a].absorb(moved)
            else:
                self.decls[a] = moved

    def find(self, key: Optional[Key]) -> Optional[Decl]:
        """Returns the entity of a key, else the only entity with its USR."""
        if key is None:
            return None
        found = self.decls.get(self.root_of(key))
        if found is not None:
            return found
        if self._by_usr is None:
            self._by_usr = {}
            for (usr, _), d in self.decls.items():
                self._by_usr.setdefault(usr, []).append(d)
        same = self._by_usr.get(key[0], [])
        return same[0] if len(same) == 1 else None

    def first(self, keys: list[Key]) -> Optional[Decl]:
        """Returns the first entity that a list of keys finds."""
        for key in keys:
            found = self.find(key)
            if found is not None:
                return found
        return None

    def choose_specializations(self) -> None:
        """Puts the matching partial specialization in front of each template that depends on a parameter.

        The compiler takes the most specialized one of those whose arguments
        fit. Where the text cannot tell which one that is, the template stays,
        and `unsure` counts the case. The text cannot tell whether a
        constraint holds, so a constrained specialization that fits leaves the
        choice open, unless a more specialized one fits too.
        """
        specs: dict[str, list[tuple[tuple[str, ...], bool, Key]]] = {}
        for key, d in self.decls.items():
            if d.specializes:
                specs.setdefault(d.specializes, []).append((d.pattern_args, d.constrained, key))
        for keys, usr, arguments in self.dependent:
            of_template = specs.get(usr, [])
            # Bare parameters that all differ name the template itself, unless a constraint may pick another.
            bare = len(set(arguments)) == len(arguments) and all(map(source.PARAMETER.fullmatch, arguments))
            if bare and not any(constrained for _, constrained, _ in of_template):
                continue
            fits: list[tuple[tuple[str, ...], Key]] = []
            held: list[tuple[str, ...]] = []
            unsure = False
            for pattern, constrained, key in of_template:
                fit = source.arguments_fit(pattern, arguments)
                if constrained and fit is not False:
                    held.append(pattern)
                elif fit:
                    fits.append((pattern, key))
                unsure = unsure or fit is None
            best = [(pattern, key) for pattern, key in fits if all(source.arguments_fit(other, pattern) for other, _ in fits)]
            if len(best) == 1 and all(_narrower(best[0][0], other) for other in held):
                keys.insert(0, best[0][1])
            elif fits or held or unsure:
                self.unsure += 1

    def place_macro_uses(self) -> None:
        """Gives each macro use to the function whose body holds it."""
        for spans in self.bodies.values():
            spans.sort(key=lambda s: (s[0], s[1]))
        for path, off, line, key in self.macro_uses:
            spans = self.bodies.get(path, [])
            i = bisect_right(spans, off, key=lambda s: s[0]) - 1
            while i >= 0:
                start, end, occ = spans[i]
                if off < end:
                    occ.uses.append(Use(line, "call", [key]))
                    break
                i -= 1


class Walker:
    """Walks the translation units of one project into an Index."""

    def __init__(self, lib: L.Lib, project: Project) -> None:
        """Prepares a walk over a project's units."""
        #: The loaded libclang.
        self.lib = lib
        #: The project to read.
        self.p = project
        #: The facts so far.
        self.index = Index()
        #: The declarations, macros and uses that an earlier unit recorded.
        self.seen: set[tuple[str, int, str]] = set()
        #: The path in scope of each name that Clang gives a file, for one unit.
        self.files: dict[str, Optional[str]] = {}
        #: Each file's text; one character stands for one byte.
        self.texts: dict[str, str] = {}
        #: The macro that guards each header.
        self.guards: dict[str, str] = {}
        #: The folder that relative names start from, for one unit.
        self.workdir = project.root

    # Files and text.

    def file_of(self, name: str) -> Optional[str]:
        """Returns the absolute path of a file in scope, or None for any other file."""
        if not name:
            return None
        if name not in self.files:
            path = self.absolute(name)
            self.files[name] = path if self.p.in_scope(path) else None
        return self.files[name]

    def absolute(self, name: str) -> str:
        """Returns the absolute path of a file that Clang names, with links followed for a file out of scope."""
        path = os.path.normpath(os.path.join(self.workdir, name))
        return path if self.p.in_scope(path) else os.path.realpath(path)

    def text(self, path: str) -> str:
        """Returns a file's text, read once.

        Clang counts bytes, so each character of the text stands for one
        byte; `slice` turns a part of it back into real text.
        """
        if path not in self.texts:
            try:
                with open(path, "rb") as f:
                    self.texts[path] = f.read().decode("latin-1")
            except OSError:
                self.texts[path] = ""
        return self.texts[path]

    def slice(self, path: str, start: int, end: int) -> str:
        """Returns the text between two offsets of a file."""
        return real_text(self.text(path)[start:end])

    def cursor_text(self, c: L.Cursor, path: str) -> str:
        """Returns a cursor's source text."""
        (_, _, _, start), (_, _, _, end) = self.lib.extent(c)
        return self.slice(path, start, end)

    # Keys.

    def key_of(self, c: L.Cursor) -> Optional[Key]:
        """Returns the key of a declaration in scope, or None."""
        path = self.file_of(self.lib.location(c)[0])
        if path is None:
            return None
        usr = self.lib.usr(c)
        return (usr, path) if usr else None

    def keys_of(self, c: L.Cursor, defined_here: bool = False) -> list[Key]:
        """Returns the keys that may name a referenced declaration, best first.

        An instance of a template leads to the template it comes from. The
        list stays empty when all of them sit outside the project. With
        `defined_here`, a function that a header outside the project declares
        gives a key without a file, since a source file of the project may
        define it.
        """
        out: list[Key] = []
        at: Optional[L.Cursor] = c
        for _ in range(8):
            if at is None:
                break
            key = self.key_of(at)
            if key is not None:
                out.append(key)
            elif defined_here and at.kind in CALLABLES and self.lib.clang_getCursorLinkage(at) == L.LINKAGE_EXTERNAL:
                out.append((self.lib.usr(at), ""))
            at = self.lib.template_of(at)
        return out

    # Units.

    def run(self) -> Index:
        """Parses every unit, then each mapped header that no unit included."""
        index = self.lib.clang_createIndex(0, 0)
        try:
            for unit in self.p.units:
                self.parse(index, unit.path, ["-x", "c++"] + unit.args)
            for path in sorted(self.p.mapped):
                if path not in self.index.seen_files and is_header(path):
                    self.parse(index, path, ["-x", "c++-header"] + self.p.flags_near(path))
        finally:
            self.lib.clang_disposeIndex(index)
        self.index.place_macro_uses()
        self.index.choose_specializations()
        return self.index

    def parse(self, index: int, path: str, args: list[str]) -> None:
        """Parses one unit and walks it."""
        prefix = "-working-directory="
        self.workdir = next((a[len(prefix) :] for a in args if a.startswith(prefix)), self.p.root)
        self.files = {}
        # -idirafter puts the stand-ins last, so a real framework wins.
        tu, errors = self.lib.parse(index, path, args + ["-idirafter", STUBS])
        self.index.parsed += 1
        self.index.seen_files.add(path)
        if errors:
            first = errors[0]
            if self.p.forces_outside(args):
                # Clang's message may quote the file that the flag forces in.
                first = replace(first, message="Clang's message stays out, because -include or -imacros names a file outside the root")
            self.index.errors[path] = replace(first, file=self.absolute(first.file) if first.file else "")
        if not tu:
            return
        try:
            root = self.lib.clang_getTranslationUnitCursor(tu)
            for c in self.lib.children(root):
                self.visit(c)
        finally:
            self.lib.clang_disposeTranslationUnit(tu)

    # The walk.

    def visit(self, c: L.Cursor) -> None:
        """Visits one cursor at namespace level."""
        k = c.kind
        name, line, column, off = self.lib.location(c)
        path = self.file_of(name)
        if path is None:
            # An extern "C" block may start in a header outside the project
            # and hold nothing of it; a namespace in scope starts in scope.
            return
        self.index.seen_files.add(path)
        if k == L.INCLUSION_DIRECTIVE:
            self.include(c, path, off)
        elif k == L.MACRO_EXPANSION:
            self.expansion(c, path, line, off)
        elif k == L.MACRO_DEFINITION:
            self.macro(c, path, line, column, off)
        elif k in (L.NAMESPACE, L.LINKAGE_SPEC):
            for child in self.lib.children(c):
                self.visit(child)
        elif k in DECLS or k == L.UNEXPOSED_DECL:
            self.declaration(c, path)

    def include(self, c: L.Cursor, path: str, off: int) -> None:
        """Records one #include that a file in scope writes."""
        included = self.lib.included_file(c)
        target = self.file_of(included)
        if target is not None:
            self.index.seen_files.add(target)
        if not self.first_time(path, off, "#include"):
            return
        if target is not None:
            targets = self.index.includes.setdefault(path, {})
            targets[target] = targets.get(target, 0) + 1
        elif not included or not self.p.under_root(os.path.normpath(os.path.join(self.workdir, included))):
            self.index.outside.setdefault(path, set()).add(self.lib.spelling(c))

    def first_time(self, path: str, off: int, what: str) -> bool:
        """Reports whether no earlier unit recorded this thing at this place."""
        key = (path, off, what)
        if key in self.seen:
            return False
        self.seen.add(key)
        return True

    def macro(self, c: L.Cursor, path: str, line: int, column: int, off: int) -> None:
        """Records a macro that a file of the project defines; include guards stay out."""
        name = self.lib.spelling(c)
        key: Key = ("macro:" + name, path)
        if not self.first_time(path, off, key[0]):
            return
        if path not in self.guards:
            self.guards[path] = source.include_guard(self.text(path))
        if self.guards[path] == name:
            return
        (_, first, _, start), (_, last, _, end) = self.lib.extent(c)
        d = self.index.decls.get(key)
        if d is None:
            d = Decl(ckind=L.MACRO_DEFINITION, name=name, scope=[])
            self.index.decls[key] = d
            text = self.slice(path, start, end)
            if self.lib.clang_Cursor_isMacroFunctionLike(c):
                d.kind, d.lkind = "macro", "function-like macro"
                head = re.match(r"\w+\s*\((.*?)\)", text, re.DOTALL)
                names = [n.strip() for n in head.group(1).replace("\\\n", " ").split(",")] if head else []
                d.params = [Param(name=n, type="", refs=[], pack=n.endswith("...")) for n in names if n]
            else:
                d.kind, d.lkind = "constant", "macro"
                d.value = source.cut(source.one_line(text[len(name) :]))
        comment = real_text(source.comment_above(self.text(path), off))
        if comment:
            d.comments.setdefault((path, off), comment)
        d.occurrences.append(Occurrence(path, first, last, column, True, start, off, end))

    def expansion(self, c: L.Cursor, path: str, line: int, off: int) -> None:
        """Records a macro's use, for calls and for test names."""
        name = self.lib.spelling(c)
        # A macro inside another macro's body has the place of the outer
        # one; only a name that the file itself writes counts.
        if not self.text(path).startswith(name, off) or not self.first_time(path, off, "use:" + name):
            return
        if path in self.p.tests and name in TEST_MACROS:
            test = test_name(name, source.macro_arguments(self.cursor_text(c, path)))
            self.index.test_macros.setdefault(path, []).append(TestMacro(line, off, test))
            return
        ref = self.lib.referenced(c)
        if ref is None or not self.lib.clang_Cursor_isMacroFunctionLike(ref):
            return
        target = self.file_of(self.lib.location(ref)[0])
        if target is not None:
            self.index.macro_uses.append((path, off, line, ("macro:" + name, target)))

    # Declarations.

    def declaration(self, c: L.Cursor, path: str) -> None:
        """Records one declaration, unless an earlier unit did."""
        usr = self.lib.usr(c)
        name = self.lib.spelling(c)
        if not usr or not name or name.startswith("<deduction guide"):
            return
        key: Key = (usr, path)
        canonical = self.key_of(self.lib.clang_getCanonicalCursor(c))
        if canonical is not None and canonical != key:
            self.index.join(key, canonical)
        (_, line, _, start), (_, end_line, _, end) = self.lib.extent(c)
        definition = self.lib.is_definition(c)
        # A macro may write a class and the body of its member at one place.
        if not self.first_time(path, start, ("definition:" if definition else "") + usr):
            return
        _, _, column, name_at = self.lib.location(c)
        occ = Occurrence(path, line, end_line, column, definition, start, name_at, end)
        head = self.slice(path, start, max(start, name_at))
        if c.kind == L.UNEXPOSED_DECL:
            # Clang's C interface has no kind for a variable template. Other
            # declarations without a kind declare nothing that the map shows.
            if head.lstrip().startswith("template"):
                self.variable_template(c, key, occ, head)
            return
        if re.match(r"\s*(extern\s+)?template\b(?!\s*<)", head):
            return  # An explicit instantiation declares nothing new.
        kids = self.lib.children(c)
        found = self.index.decls.get(self.index.root_of(key))
        d = found if found is not None else self.describe(c, name, occ)
        if found is None:
            self.index.decls[self.index.root_of(key)] = d
        d.occurrences.append(occ)
        self.comment(c, d)
        self.words(c, d, head, occ, kids)
        self.details(c, d, occ, kids)

    def variable_template(self, c: L.Cursor, key: Key, occ: Occurrence, head: str) -> None:
        """Records a variable template from its text; Clang's C interface shows no more."""
        root = self.index.root_of(key)
        d = self.index.decls.get(root)
        if d is None:
            d = self.qualify(c, self.lib.spelling(c))
            constant = re.search(r"\b(constexpr|const)\b", head) is not None
            d.kind, d.lkind = "constant" if constant else "variable", "variable template"
            self.index.decls[root] = d
        arguments = source.template_arguments(head.lstrip()[len("template") :])
        d.type_params = d.type_params or arguments
        d.modifiers.add("template")
        d.modifiers |= written_words(head)
        if owner_word(d):
            d.modifiers.add(d.access)
        if d.kind == "constant" and not d.value:
            d.value = source.value_after(self.slice(occ.path, occ.name_at, occ.end))
        d.occurrences.append(occ)
        self.comment(c, d)

    def comment(self, c: L.Cursor, d: Decl) -> None:
        """Keeps the doc comment that Clang attaches to a declaration."""
        text, name, off = self.lib.raw_comment(c)
        path = self.file_of(name)
        if text and path is not None:
            d.comments.setdefault((path, off), text)

    def access(self, c: L.Cursor) -> str:
        """Returns a member's access, or ""."""
        return {L.PUBLIC: "public", L.PROTECTED: "protected", L.PRIVATE: "private"}.get(self.lib.clang_getCXXAccessSpecifier(c), "")

    def qualify(self, c: L.Cursor, name: str) -> Decl:
        """Starts a new entity with the namespaces and the classes around it."""
        lib = self.lib
        d = Decl(ckind=c.kind, name=name, scope=[], access=self.access(c))
        parent = lib.semantic_parent(c)
        first, hidden = True, False
        while parent is not None and parent.kind != L.TRANSLATION_UNIT:
            if parent.kind == L.NAMESPACE:
                if lib.clang_Cursor_isAnonymous(parent):
                    d.scope.insert(0, "<anonymous>")
                elif not lib.clang_Cursor_isInlineNamespace(parent):
                    d.scope.insert(0, lib.spelling(parent))
            elif parent.kind in RECORDS or parent.kind == L.ENUM_DECL:
                if first:
                    d.member = True
                    d.owner = self.key_of(parent)
                    pattern = lib.template_of(parent)
                    if pattern is not None:
                        d.of_instance, d.patterns = True, self.keys_of(pattern)
                if not lib.clang_Cursor_isAnonymous(parent):
                    # A template shows its own parameters as arguments.
                    shown = lib.spelling(parent) if parent.kind == L.CLASS_TEMPLATE else lib.display_name(parent)
                    d.around.insert(0, source.without_places(shown))
                hidden = hidden or self.access(parent) == "private"
            if parent.kind != L.LINKAGE_SPEC:
                first = False
            parent = lib.semantic_parent(parent)
        # The header declares a member's template, not its specializations.
        pattern = lib.template_of(c) if d.member else None
        declared, _, _, _ = lib.location(lib.clang_getCanonicalCursor(pattern if pattern is not None else c))
        d.public_outside = not hidden and is_header(declared) and self.file_of(declared) is None
        return d

    def constrained(self, c: L.Cursor, occ: Occurrence) -> bool:
        """Reports whether a partial specialization has a constraint.

        The text shows a `requires` clause. The cursors show a concept in the
        list of parameters, and a clause that a macro writes.
        """
        if source.constrains(self.slice(occ.path, occ.start, occ.name_at)):
            return True
        for ch in self.lib.children(c):
            if self.lib.location(ch)[3] >= occ.name_at:
                continue
            if ch.kind in TEMPLATE_PARAMS:
                if any(self.is_concept(g) for g in self.lib.children(ch)):
                    return True
            elif 100 <= ch.kind < 200 or self.is_concept(ch):  # An expression.
                return True
        return False

    def is_concept(self, c: L.Cursor) -> bool:
        """Reports whether a cursor names a concept."""
        ref = self.lib.referenced(c) if c.kind == L.TEMPLATE_REF else None
        return ref is not None and ref.kind == L.CONCEPT_DECL

    def describe(self, c: L.Cursor, name: str, occ: Occurrence) -> Decl:
        """Decides the name, the kind and the language's word of a new entity."""
        lib, k = self.lib, c.kind
        d = self.qualify(c, name)
        d.internal = lib.clang_getCursorLinkage(c) in (L.LINKAGE_INTERNAL, L.LINKAGE_UNIQUE_EXTERNAL) or "<anonymous>" in d.scope
        special = k in RECORDS | CALLABLES and k not in (L.FUNCTION_TEMPLATE, L.CLASS_TEMPLATE) and lib.template_of(c) is not None
        if special or k == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
            after = self.slice(occ.path, occ.name_at, occ.end)
            if after.startswith(name):
                arguments = source.template_arguments(after[len(name) :])
                d.name += re.sub(r"^<\s+|\s+(?=>$)", lambda m: m.group(0).strip(), arguments)
        if k == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
            primary = lib.template_of(c)
            if primary is not None:
                d.specializes = lib.usr(primary)
                d.pattern_args = source.readable_patterns(d.name[len(name) :], lib.template_arguments(c))
                d.constrained = self.constrained(c, occ)
        inner = lib.clang_getTemplateCursorKind(c) if k in TEMPLATE_KINDS and k != L.CONCEPT_DECL else k
        if k in RECORDS:
            word = {L.STRUCT_DECL: "struct", L.UNION_DECL: "union"}.get(inner, "class")
            d.kind = "class" if word == "class" else "struct"
            d.lkind = word
            if k == L.CLASS_TEMPLATE:
                d.lkind = word + " template"
            elif k == L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
                d.lkind = "partial specialization"
            elif special and d.name != name:
                d.lkind = "explicit specialization"
            d.unnamed = bool(lib.clang_Cursor_isAnonymous(c))
        elif k == L.ENUM_DECL:
            d.kind, d.lkind = "enum", "enum class" if lib.clang_EnumDecl_isScoped(c) else "enum"
            d.unnamed = bool(lib.clang_Cursor_isAnonymous(c))
        elif k == L.ENUM_CONSTANT_DECL:
            d.kind, d.lkind = "constant", "enumerator"
        elif k == L.FIELD_DECL:
            d.kind, d.lkind = "field", "data member"
        elif k == L.VAR_DECL:
            if lib.is_const_type(c):
                d.kind, d.lkind = "constant", "static constant" if d.member else "constant"
            else:
                d.kind, d.lkind = ("field", "static data member") if d.member else ("variable", "variable")
        elif k in (L.TYPEDEF_DECL, L.TYPE_ALIAS_DECL, L.TYPE_ALIAS_TEMPLATE_DECL):
            d.kind = "type_alias"
            d.lkind = {L.TYPEDEF_DECL: "typedef", L.TYPE_ALIAS_DECL: "type alias"}.get(k, "alias template")
        elif k == L.CONCEPT_DECL:
            d.kind, d.lkind = "trait", "concept"
        else:
            self.describe_callable(c, d, name, inner, special)
            if d.lkind == "conversion operator":
                # Clang spells a template's parameters by number here.
                written = re.match(r"operator\b[^(]*", self.slice(occ.path, occ.name_at, occ.end))
                d.name = source.one_line(written.group(0)) if written else d.name
        return d

    def describe_callable(self, c: L.Cursor, d: Decl, name: str, inner: int, special: bool) -> None:
        """Decides the kind and the language's word of a function."""
        operator = re.match(r"operator\b", name) is not None
        template = c.kind == L.FUNCTION_TEMPLATE
        if inner == L.CONSTRUCTOR:
            d.kind, d.lkind = "constructor", "constructor template" if template else "constructor"
            d.name = name.split("<")[0]
        elif inner == L.DESTRUCTOR:
            d.kind, d.lkind = "method", "destructor"
            d.name = name.split("<")[0]
        elif inner == L.CONVERSION_FUNCTION:
            d.kind, d.lkind = "method", "conversion operator"
        elif inner == L.CXX_METHOD:
            static = self.lib.clang_CXXMethod_isStatic(c)
            word = "static member function" if static else "member function"
            d.kind, d.lkind = "method", "operator" if operator else word + " template" if template else word
        else:
            d.kind, d.lkind = "function", "operator" if operator else "function template" if template else "function"
        # `Box<char>::get` specializes a member through the arguments of its class.
        through_class = inner == L.CXX_METHOD and d.of_instance
        if special and (through_class or d.name != name and d.kind in ("function", "method")):
            d.lkind = "explicit specialization"

    def words(self, c: L.Cursor, d: Decl, head: str, occ: Occurrence, kids: list[L.Cursor]) -> None:
        """Adds the modifiers, attributes and template parameters of one declaration."""
        lib, k, mods = self.lib, c.kind, d.modifiers
        if owner_word(d):
            mods.add(d.access)
        mods |= written_words(head)
        if d.member and k == L.VAR_DECL:
            mods.add("static")  # Only the class writes the word, not a definition outside it.
        for ch in kids:
            if ch.kind == L.CXX_FINAL_ATTR:
                mods.add("final")
            elif ch.kind == L.CXX_OVERRIDE_ATTR:
                mods.add("override")
        if k in TEMPLATE_KINDS and k != L.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION:
            mods.add("template")
        if k in TEMPLATE_KINDS and not d.type_params:
            params = [source.one_line(self.cursor_text(ch, occ.path)) for ch in kids if ch.kind in TEMPLATE_PARAMS]
            if params:
                d.type_params = "<" + ", ".join(params) + ">"
        if k in RECORDS and lib.clang_CXXRecord_isAbstract(c):
            mods.add("abstract")
        if k in CALLABLES:
            if lib.clang_getCursorExceptionSpecificationType(c) in L.NOTHROW_SPECS:
                mods.add("noexcept")
            if d.member:
                for test, word in [
                    (lib.clang_CXXMethod_isStatic, "static"),
                    (lib.clang_CXXMethod_isVirtual, "virtual"),
                    (lib.clang_CXXMethod_isPureVirtual, "abstract"),
                    (lib.clang_CXXMethod_isConst, "const"),
                    (lib.clang_CXXMethod_isDefaulted, "defaulted"),
                    (lib.clang_CXXMethod_isDeleted, "deleted"),
                    (lib.clang_CXXMethod_isExplicit, "explicit"),
                ]:
                    if test(c):
                        mods.add(word)
        if lib.clang_getCursorAvailability(c) == L.AVAILABILITY_DEPRECATED:
            mods.add("deprecated")
        for a in source.attributes(self.attribute_text(occ)):
            if a not in d.attributes:
                d.attributes.append(a)

    def attribute_text(self, occ: Occurrence) -> str:
        """Returns the text that may hold a declaration's `[[...]]` attributes.

        Clang leaves attributes in front of a declaration out of its extent,
        so the text starts at the attributes that end right before it.
        """
        before = self.text(occ.path)[max(0, occ.start - 400) : occ.start]
        m = re.search(r"(\[\[(?:(?!\]\]).)*\]\]\s*)+$", before, re.DOTALL)
        return self.slice(occ.path, occ.start - (len(m.group(0)) if m else 0), occ.name_at)

    def details(self, c: L.Cursor, d: Decl, occ: Occurrence, kids: list[L.Cursor]) -> None:
        """Reads one declaration's children: members, parameters, types, bases and bodies."""
        lib, k, path = self.lib, c.kind, occ.path
        if k in RECORDS:
            if occ.definition:
                self.members(d, kids, path)
        elif k == L.ENUM_DECL:
            for ch in kids:
                if ch.kind == L.ENUM_CONSTANT_DECL:
                    self.member(ch)
        elif k == L.ENUM_CONSTANT_DECL:
            d.value = d.value or source.value_after(self.cursor_text(c, path))
        elif k in (L.FIELD_DECL, L.VAR_DECL):
            if d.type is None:
                d.type = (self.type_text(lib.type_spelling(c)), self.type_refs(kids, path, True))
            if d.kind == "constant" and not d.value:
                d.value = source.value_after(self.slice(path, occ.name_at, occ.end))
        elif k in (L.TYPEDEF_DECL, L.TYPE_ALIAS_DECL, L.TYPE_ALIAS_TEMPLATE_DECL):
            alias = next((ch for ch in kids if ch.kind == L.TYPE_ALIAS_DECL), c) if k == L.TYPE_ALIAS_TEMPLATE_DECL else c
            if d.type is None:
                inside = lib.children(alias)
                refs = self.type_refs(inside, path, True)
                # `typedef struct { ... } Name;` defines the type in place.
                refs += [keys for keys in (self.keys_of(ch) for ch in inside if ch.kind in RECORDS or ch.kind == L.ENUM_DECL) if keys]
                d.type = (self.type_text(lib.typedef_spelling(alias)), refs)
        elif k == L.CONCEPT_DECL:
            d.value = d.value or source.value_after(self.slice(path, occ.name_at, occ.end))
        else:
            self.callable(c, d, occ, kids)

    def members(self, d: Decl, kids: list[L.Cursor], path: str) -> None:
        """Records the bases and the members of a class."""
        for ch in kids:
            if ch.kind == L.CXX_BASE_SPECIFIER:
                text = self.type_text(self.lib.type_spelling(ch))
                record = self.lib.record_of_type(ch)
                keys = self.keys_of(record) if record is not None else []
                begin = self.lib.extent(ch)[0][3]
                for g in self.lib.children(ch):
                    before = self.text(path)[begin : self.lib.extent(g)[0][3]]
                    # A name between angle brackets is an argument of the
                    # base, as Book is in std::vector<Book>, and no base.
                    if g.kind in TYPE_REFS and before.count("<") == before.count(">"):
                        # The class itself first, then an alias for it.
                        for more in self.type_refs([g], path):
                            keys += more
                if all(text != t for _, t in d.bases):
                    d.bases.append((keys, text))
                    written = self.slice(path, begin, self.lib.extent(ch)[1][3])
                    d.base_names.append((self.named_class(ch, written), keys))
                    self.depends(keys, record, ch)
            elif ch.kind == L.FRIEND_DECL:
                # A friend with a body defines a function of the namespace.
                for g in self.lib.children(ch):
                    if g.kind in (L.FUNCTION_DECL, L.FUNCTION_TEMPLATE) and self.lib.is_definition(g):
                        self.member(g)
                        key = self.key_of(g)
                        friend = self.index.decls.get(self.index.root_of(key)) if key is not None else None
                        if friend is not None:
                            friend.modifiers.add("friend")
            elif ch.kind in DECLS or ch.kind == L.UNEXPOSED_DECL:
                self.member(ch)

    def depends(self, keys: list[Key], record: Optional[L.Cursor], c: L.Cursor) -> None:
        """Notes a class template that a base or an object names with arguments that depend on a parameter.

        Clang gives the primary template for it. Once the walk has met every
        partial specialization, `choose_specializations` picks among them.
        """
        if record is None or record.kind != L.CLASS_TEMPLATE:
            return
        self.index.dependent.append((keys, self.lib.usr(record), self.lib.template_arguments(c)))

    def member(self, c: L.Cursor) -> None:
        """Records a declaration inside a class or enum."""
        path = self.file_of(self.lib.location(c)[0])
        if path is not None:
            self.declaration(c, path)

    def callable(self, c: L.Cursor, d: Decl, occ: Occurrence, kids: list[L.Cursor]) -> None:
        """Reads a function's parameters, result, overrides and body."""
        lib, path = self.lib, occ.path
        params = [self.param(ch, path) for ch in kids if ch.kind == L.PARM_DECL]
        d.params = better_params(d.params, params) if d.params else params
        d.variadic = d.variadic or lib.is_variadic(c)
        if d.result is None and d.kind in ("function", "method") and d.lkind != "destructor":
            d.result = (self.type_text(lib.result_spelling(c)), self.type_refs(kids, path))
        if not d.overrides:
            d.overrides = [keys for keys in (self.keys_of(o, True) for o in lib.overridden(c)) if keys]
        if not occ.definition:
            return
        body = [ch for ch in kids if ch.kind not in (L.PARM_DECL, L.TYPE_REF, L.TEMPLATE_REF, L.NAMESPACE_REF) and ch.kind not in TEMPLATE_PARAMS]
        for ch in body:
            if ch.kind == L.COMPOUND_STMT:
                occ.body = lib.extent(ch)[0][3]
        if path in self.p.tests:
            fn = TestFn(path=path, start=occ.start)
            for ch in body:
                self.test_uses(ch, fn.uses)
            self.index.test_fns.append(fn)
            return
        self.index.bodies.setdefault(path, []).append((occ.start, occ.end, occ))
        for ch in body:
            self.body_uses(ch, occ)

    # Types.

    def type_text(self, spelling: str) -> str:
        """Returns a type as Clang spells it, without the place of an unnamed one."""
        return source.without_places(spelling)

    def param(self, p: L.Cursor, path: str) -> Param:
        """Reads one parameter's name, type, the types it names and its default."""
        lib = self.lib
        kids = lib.children(p)
        text = self.type_text(lib.type_spelling(p))
        _, _, _, name_at = lib.location(p)
        (_, _, _, start), (_, _, _, end) = lib.extent(p)
        default = ""
        if any(ch.kind not in TYPE_REFS and ch.kind not in (L.NAMESPACE_REF, L.PARM_DECL) for ch in kids):
            after = self.slice(path, max(start, name_at), end)
            default = source.value_after(after) if "=" in after else ""
        return Param(name=lib.spelling(p), type=text, refs=self.type_refs(kids, path, True), default=default, pack=text.endswith("..."))

    def type_refs(self, kids: list[L.Cursor], path: str, nested: bool = False) -> list[list[Key]]:
        """Returns the keys of the types that a declaration's type names, as written.

        A name in front of `::` only leads to the type, as `Library` does in
        `Library::Refusal`, or to the declaration's own name, as in
        `Loan Library::borrow(...)`. It names no type of its own. `nested`
        adds the types in the parameters of a function type.
        """
        out: list[list[Key]] = []
        text = self.text(path)
        for ch in kids:
            if ch.kind == L.PARM_DECL and nested:
                # A function type, such as bool(const Book&), holds parameters.
                out += [keys for keys in self.type_refs(self.lib.children(ch), path, True) if keys not in out]
            if ch.kind not in TYPE_REFS:
                continue
            ref = self.lib.referenced(ch)
            if ref is None or ref.kind in TEMPLATE_PARAMS:
                continue
            end = self.lib.extent(ch)[1][3]
            after = text[end : end + 400].lstrip()
            if after.startswith("<"):
                after = after[len(raw_template_arguments(after)) :].lstrip()
            if after.startswith("::"):
                continue
            keys = self.keys_of(ref)
            if keys and keys not in out:
                out.append(keys)
        return out

    # Bodies.

    def body_uses(self, c: L.Cursor, occ: Occurrence) -> None:
        """Records each use of a function inside a body, lambdas and local classes included."""
        lib = self.lib
        # Each entry holds a cursor and the USR that the call around it
        # already counts, so that the callee's name counts once.
        stack: list[tuple[L.Cursor, str]] = [(c, "")]
        while stack:
            n, counted = stack.pop()
            kids = lib.children(n)
            if n.kind == L.CALL_EXPR:
                counted = self.call(n, kids, occ)
            elif n.kind in (L.DECL_REF_EXPR, L.MEMBER_REF_EXPR):
                ref = lib.referenced(n)
                if ref is not None and ref.kind in CALLABLES:
                    if lib.usr(ref) != counted:
                        keys = self.keys_of(ref, True)
                        if keys:
                            occ.uses.append(Use(lib.location(n)[1], "value", keys))
                    counted = ""
            stack.extend((ch, counted) for ch in reversed(kids))

    def call(self, n: L.Cursor, kids: list[L.Cursor], occ: Occurrence) -> str:
        """Records one call and returns the USR of the function it resolved to."""
        lib = self.lib
        line = lib.location(n)[1]
        ref = lib.referenced(n)
        if ref is not None:
            if ref.kind not in CALLABLES:
                # A call through a pointer or a callable object: Clang names
                # the variable, not the code that runs.
                occ.uses.append(Use(line, "pointer", []))
                return ""
            occ.uses.append(Use(line, "call", self.keys_of(ref, True)))
            return lib.usr(ref)
        arguments = lib.clang_Cursor_getNumArguments(n)
        callee = kids[0] if kids else None
        if callee is None:
            occ.uses.append(Use(line, "open", []))
            return ""
        open_name = self.overloaded(callee)
        if open_name is not None:
            overloads = lib.overloads(open_name)
            candidates = [keys for keys in (self.keys_of(o) for o in overloads) if keys]
            if overloads and not candidates:
                occ.uses.append(Use(line, "call", []))  # Outside functions only.
            else:
                occ.uses.append(Use(line, "candidates", candidates, arguments))
        elif callee.kind == L.MEMBER_REF_EXPR:
            objects = lib.children(callee)
            record = lib.record_of_type(objects[0]) if objects else None
            if record is not None and record.kind in TEMPLATE_PARAMS:
                record = None
            keys = self.keys_of(record) if record is not None else []
            if record is not None and not keys:
                occ.uses.append(Use(line, "call", []))  # A member of an outside class.
            else:
                if objects:
                    self.depends(keys, record, objects[0])
                occ.uses.append(Use(line, "name", keys, arguments, source.last_name(self.cursor_text(callee, occ.path))))
        else:
            occ.uses.append(self.qualified(callee, occ.path, line, arguments))
        return ""

    def qualified(self, callee: L.Cursor, path: str, line: int, arguments: int) -> Use:
        """Records an open call that writes its class in front, as `Base<T>::parse(ctx)` does."""
        text = self.cursor_text(callee, path)
        front = source.qualifier(text)
        name = source.last_name(text)
        if callee.kind != L.DECL_REF_EXPR or not front or not name:
            return Use(line, "open", [])
        return Use(line, "qualified", [], arguments, name, self.named_class(callee, front))

    def named_class(self, c: L.Cursor, written: str, depth: int = 0) -> Optional[tuple[str, str]]:
        """Returns the class that a base or a qualifier names: its USR and its written arguments.

        The cursor's references tell which class of that name it is, so a
        class of another namespace does not count. Aliases are followed.
        """
        text = source.type_name(written)
        front = source.qualifier(text)
        last = text[len(front) + 2 :] if front else text
        simple = last.split("<", 1)[0]
        for ch in self.lib.children(c):
            ref = self.lib.referenced(ch) if ch.kind in TYPE_REFS else None
            if ref is None or self.lib.spelling(ref) != simple:
                continue
            if ref.kind in (L.TYPE_ALIAS_DECL, L.TYPEDEF_DECL):
                return self.named_class(ref, self.type_text(self.lib.typedef_spelling(ref)), depth + 1) if depth < 4 else None
            return self.lib.usr(ref), last[len(simple) :]
        return None

    def overloaded(self, callee: L.Cursor) -> Optional[L.Cursor]:
        """Returns the open set of functions that a callee names, if it names one."""
        at: Optional[L.Cursor] = callee
        for _ in range(4):
            if at is None:
                return None
            if at.kind == L.OVERLOADED_DECL_REF:
                return at
            kids = self.lib.children(at)
            at = next((k for k in kids if k.kind == L.OVERLOADED_DECL_REF), kids[0] if kids else None)
        return None

    def test_uses(self, c: L.Cursor, out: list[list[Key]]) -> None:
        """Records each declaration in scope that a test's body names."""
        stack = [c]
        while stack:
            n = stack.pop()
            if n.kind in USES:
                ref = self.lib.referenced(n)
                if ref is not None and ref.kind in DECLS:
                    keys = self.keys_of(ref, True)
                    if keys and keys not in out:
                        out.append(keys)
            stack.extend(self.lib.children(n))


def real_text(text: str) -> str:
    """Turns text with one character per byte into real text."""
    return text.encode("latin-1").decode("utf-8", "replace")


def owner_word(d: Decl) -> bool:
    """Reports whether a declaration's access counts as one of its modifiers."""
    return d.member and bool(d.access) and d.ckind != L.ENUM_CONSTANT_DECL


def raw_template_arguments(text: str) -> str:
    """Returns the `<...>` that starts the text as it stands, or one character."""
    depth = 0
    for i, t in enumerate(text):
        depth += {"<": 1, ">": -1}.get(t, 0)
        if depth == 0:
            return text[: i + 1]
    return text[:1]


#: The words in front of a name that become modifiers.
_WORDS = re.compile(r"\b(constexpr|consteval|constinit|inline|explicit|extern|mutable|virtual|static|thread_local|friend)\b")


def written_words(head: str) -> set[str]:
    """Returns the modifiers that the text in front of a declaration's name writes."""
    code = source.one_line(head)
    if code.startswith("template"):
        # A template's parameters may hold such words of their own.
        code = code[len("template") + len(source.template_arguments(code[len("template") :])) :]
    while "(" in code:
        shorter = re.sub(r"\([^()]*\)", " ", code)
        if shorter == code:
            break
        code = shorter
    return set(_WORDS.findall(code)) - ({"extern"} if '"C' in code else set())


def test_name(macro: str, arguments: list[str]) -> str:
    """Builds a test's name from its macro's arguments.

    `TEST(Suite, Name)` gives `Suite.Name`, as GoogleTest's filter writes it;
    `TEST_CASE("text", "[tag]")` gives `text`, and `SCENARIO("text")` gives
    `Scenario: text`, as Catch2 lists it.
    """
    text = next((a for a in arguments if a.startswith('"')), None)
    if text is not None:
        # Adjacent strings form one.
        joined = "".join(re.findall(r'"((?:\\.|[^"\\])*)"', text))
        name = re.sub(r"\\(.)", r"\1", joined)
        return "Scenario: " + name if macro == "SCENARIO" else name
    return ".".join(a for a in arguments[:2] if a) or macro


def parts_never_read(project: Project, index: Index) -> list[str]:
    """Lists the mapped files that no unit read, such as an `.inl` file that nothing includes."""

    def left_out() -> Iterator[str]:
        """Yields each such file, relative to the root."""
        for path in project.mapped:
            if path not in index.seen_files and os.path.splitext(path)[1] in PART_EXTENSIONS:
                yield project.local(path)

    return sorted(left_out())
