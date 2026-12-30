"""Binds the parts of libclang, Clang's stable C interface, that the adapter needs.

The binding uses ctypes from the standard library, so the adapter needs no
package from PyPI. It needs the libclang shared library of LLVM 17 or later
at run time; `candidates` says where it looks. Nothing here runs the code
under analysis: libclang parses it, as `clang -fsyntax-only` does.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import glob
import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

#: The LLVM release that the adapter's tests run with; adapters/clang/pins
#: keeps it in step with the toolchain image.
TESTED_LLVM = "22.1.8"

# Cursor kinds, from clang-c/Index.h.
UNEXPOSED_DECL = 1
STRUCT_DECL = 2
UNION_DECL = 3
CLASS_DECL = 4
ENUM_DECL = 5
FIELD_DECL = 6
ENUM_CONSTANT_DECL = 7
FUNCTION_DECL = 8
VAR_DECL = 9
PARM_DECL = 10
TYPEDEF_DECL = 20
CXX_METHOD = 21
NAMESPACE = 22
LINKAGE_SPEC = 23
CONSTRUCTOR = 24
DESTRUCTOR = 25
CONVERSION_FUNCTION = 26
TEMPLATE_TYPE_PARAMETER = 27
NON_TYPE_TEMPLATE_PARAMETER = 28
TEMPLATE_TEMPLATE_PARAMETER = 29
FUNCTION_TEMPLATE = 30
CLASS_TEMPLATE = 31
CLASS_TEMPLATE_PARTIAL_SPECIALIZATION = 32
TYPE_ALIAS_DECL = 36
CXX_ACCESS_SPECIFIER = 39
TYPE_REF = 43
CXX_BASE_SPECIFIER = 44
TEMPLATE_REF = 45
NAMESPACE_REF = 46
MEMBER_REF = 47
OVERLOADED_DECL_REF = 49
DECL_REF_EXPR = 101
MEMBER_REF_EXPR = 102
CALL_EXPR = 103
TRANSLATION_UNIT = 350
LAMBDA_EXPR = 144
COMPOUND_STMT = 202
CXX_FINAL_ATTR = 404
CXX_OVERRIDE_ATTR = 405
MACRO_DEFINITION = 501
MACRO_EXPANSION = 502
INCLUSION_DIRECTIVE = 503
TYPE_ALIAS_TEMPLATE_DECL = 601
STATIC_ASSERT = 602
FRIEND_DECL = 603
CONCEPT_DECL = 604

# Access specifiers.
PUBLIC, PROTECTED, PRIVATE = 1, 2, 3

# Linkage kinds: the first two keep a name inside its translation unit.
LINKAGE_INTERNAL, LINKAGE_UNIQUE_EXTERNAL, LINKAGE_EXTERNAL = 2, 3, 4

# The availability of a declaration that carries a deprecation mark.
AVAILABILITY_DEPRECATED = 1

# Exception specification kinds that mean the function never throws.
NOTHROW_SPECS = {1, 4, 5, 9}

# Translation unit options: keep the preprocessing record (macros and
# includes), go on after errors, and skip nothing.
TU_DETAILED_PREPROCESSING_RECORD = 0x01
TU_KEEP_GOING = 0x200

# Diagnostic severities.
SEVERITY_ERROR = 3
SEVERITY_FATAL = 4

# Visitor results.
CHILD_VISIT_CONTINUE = 1


class CXString(ctypes.Structure):
    """Holds a string that libclang owns until clang_disposeString."""

    _fields_ = [("data", ctypes.c_void_p), ("flags", ctypes.c_uint)]


class Cursor(ctypes.Structure):
    """Holds one CXCursor: a node of the syntax tree, passed by value."""

    _fields_ = [("kind", ctypes.c_int), ("xdata", ctypes.c_int), ("data", ctypes.c_void_p * 3)]


class CXType(ctypes.Structure):
    """Holds one CXType, passed by value."""

    _fields_ = [("kind", ctypes.c_int), ("data", ctypes.c_void_p * 2)]


class CXSourceLocation(ctypes.Structure):
    """Holds one CXSourceLocation, passed by value."""

    _fields_ = [("ptr_data", ctypes.c_void_p * 2), ("int_data", ctypes.c_uint)]


class CXSourceRange(ctypes.Structure):
    """Holds one CXSourceRange, passed by value."""

    _fields_ = [("ptr_data", ctypes.c_void_p * 2), ("begin_int_data", ctypes.c_uint), ("end_int_data", ctypes.c_uint)]


#: The visitor callback type of clang_visitChildren.
VISITOR = ctypes.CFUNCTYPE(ctypes.c_int, Cursor, Cursor, ctypes.py_object)

#: The functions the adapter calls: name, argument types, result type.
_FUNCTIONS: list[tuple[str, list, object]] = [
    ("clang_getClangVersion", [], CXString),
    ("clang_getCString", [CXString], ctypes.c_char_p),
    ("clang_disposeString", [CXString], None),
    ("clang_createIndex", [ctypes.c_int, ctypes.c_int], ctypes.c_void_p),
    ("clang_disposeIndex", [ctypes.c_void_p], None),
    (
        "clang_parseTranslationUnit2",
        [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)],
        ctypes.c_int,
    ),
    ("clang_disposeTranslationUnit", [ctypes.c_void_p], None),
    ("clang_getTranslationUnitCursor", [ctypes.c_void_p], Cursor),
    ("clang_getNumDiagnostics", [ctypes.c_void_p], ctypes.c_uint),
    ("clang_getDiagnostic", [ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p),
    ("clang_getDiagnosticSeverity", [ctypes.c_void_p], ctypes.c_int),
    ("clang_formatDiagnostic", [ctypes.c_void_p, ctypes.c_uint], CXString),
    ("clang_getDiagnosticLocation", [ctypes.c_void_p], CXSourceLocation),
    ("clang_disposeDiagnostic", [ctypes.c_void_p], None),
    ("clang_visitChildren", [Cursor, VISITOR, ctypes.py_object], ctypes.c_uint),
    ("clang_getCursorKind", [Cursor], ctypes.c_int),
    ("clang_getCursorSpelling", [Cursor], CXString),
    ("clang_getCursorDisplayName", [Cursor], CXString),
    ("clang_getCursorUSR", [Cursor], CXString),
    ("clang_getCursorReferenced", [Cursor], Cursor),
    ("clang_getCanonicalCursor", [Cursor], Cursor),
    ("clang_getCursorSemanticParent", [Cursor], Cursor),
    ("clang_isCursorDefinition", [Cursor], ctypes.c_uint),
    ("clang_Cursor_isNull", [Cursor], ctypes.c_int),
    ("clang_getCursorLocation", [Cursor], CXSourceLocation),
    ("clang_getCursorExtent", [Cursor], CXSourceRange),
    ("clang_getRangeStart", [CXSourceRange], CXSourceLocation),
    ("clang_getRangeEnd", [CXSourceRange], CXSourceLocation),
    (
        "clang_getExpansionLocation",
        [CXSourceLocation, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)],
        None,
    ),
    ("clang_getFileName", [ctypes.c_void_p], CXString),
    ("clang_getCursorType", [Cursor], CXType),
    ("clang_getCursorResultType", [Cursor], CXType),
    ("clang_getTypeSpelling", [CXType], CXString),
    ("clang_getTypedefDeclUnderlyingType", [Cursor], CXType),
    ("clang_isConstQualifiedType", [CXType], ctypes.c_uint),
    ("clang_getArrayElementType", [CXType], CXType),
    ("clang_isFunctionTypeVariadic", [CXType], ctypes.c_uint),
    ("clang_getCanonicalType", [CXType], CXType),
    ("clang_getTypeDeclaration", [CXType], Cursor),
    ("clang_Type_getNumTemplateArguments", [CXType], ctypes.c_int),
    ("clang_Type_getTemplateArgumentAsType", [CXType, ctypes.c_uint], CXType),
    ("clang_getPointeeType", [CXType], CXType),
    ("clang_getCursorAvailability", [Cursor], ctypes.c_int),
    ("clang_Cursor_getNumArguments", [Cursor], ctypes.c_int),
    ("clang_Cursor_getRawCommentText", [Cursor], CXString),
    ("clang_Cursor_getCommentRange", [Cursor], CXSourceRange),
    ("clang_getOverriddenCursors", [Cursor, ctypes.POINTER(ctypes.POINTER(Cursor)), ctypes.POINTER(ctypes.c_uint)], None),
    ("clang_disposeOverriddenCursors", [ctypes.POINTER(Cursor)], None),
    ("clang_CXXMethod_isVirtual", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isPureVirtual", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isStatic", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isConst", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isDefaulted", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isDeleted", [Cursor], ctypes.c_uint),
    ("clang_CXXMethod_isExplicit", [Cursor], ctypes.c_uint),
    ("clang_CXXRecord_isAbstract", [Cursor], ctypes.c_uint),
    ("clang_EnumDecl_isScoped", [Cursor], ctypes.c_uint),
    ("clang_getCXXAccessSpecifier", [Cursor], ctypes.c_int),
    ("clang_getCursorLinkage", [Cursor], ctypes.c_int),
    ("clang_getTemplateCursorKind", [Cursor], ctypes.c_int),
    ("clang_getSpecializedCursorTemplate", [Cursor], Cursor),
    ("clang_getNumOverloadedDecls", [Cursor], ctypes.c_uint),
    ("clang_getOverloadedDecl", [Cursor, ctypes.c_uint], Cursor),
    ("clang_getIncludedFile", [Cursor], ctypes.c_void_p),
    ("clang_Cursor_isMacroFunctionLike", [Cursor], ctypes.c_uint),
    ("clang_Cursor_isMacroBuiltin", [Cursor], ctypes.c_uint),
    ("clang_Cursor_isAnonymous", [Cursor], ctypes.c_uint),
    ("clang_Cursor_isInlineNamespace", [Cursor], ctypes.c_uint),
    ("clang_getCursorExceptionSpecificationType", [Cursor], ctypes.c_int),
]


@dataclass(frozen=True)
class ClangError:
    """Holds one error that Clang reports for a unit."""

    #: The message, with Clang's word for how bad it is, such as `error: ...`.
    message: str
    #: The file with the error as Clang names it, or "" when Clang names none.
    file: str = ""
    #: The line of the error in that file.
    line: int = 0


class LibclangError(Exception):
    """Reports that libclang could not be found or loaded."""


def candidates() -> list[str]:
    """Lists the places where the adapter looks for libclang, in order.

    The order: the variable `ACU_LIBCLANG` (a file or a folder), the folder
    that `llvm-config --libdir` names, the folders of the `clang` on the
    PATH, the usual folders of Debian, Fedora, Homebrew, Xcode and the LLVM
    installer for Windows, and last the name that the system's loader finds.
    No option of the request names the library, and no program runs from the
    current folder: the code under analysis, which may bring both, must not
    choose what the adapter loads.
    """
    names = {"Darwin": ["libclang.dylib"], "Windows": ["libclang.dll"]}.get(platform.system(), ["libclang.so", "libclang.so.1"])
    out: list[str] = []

    def add_path(path: str) -> None:
        """Adds a file, or each libclang inside a folder."""
        if os.path.isdir(path):
            for name in names:
                out.append(os.path.join(path, name))
            out.extend(sorted(glob.glob(os.path.join(path, "libclang-*.so*")), reverse=True))
        else:
            out.append(path)

    chosen = os.environ.get("ACU_LIBCLANG")
    if chosen:
        add_path(chosen)
    llvm_config = _program("llvm-config")
    if llvm_config:
        try:
            libdir = subprocess.run([llvm_config, "--libdir"], capture_output=True, text=True, timeout=30).stdout.strip()
            if libdir:
                add_path(libdir)
        except (OSError, subprocess.SubprocessError):
            pass
    clang = _program("clang")
    if clang:
        real = os.path.realpath(clang)
        add_path(os.path.join(os.path.dirname(os.path.dirname(real)), "lib"))
        add_path(os.path.dirname(real))
    for pattern in [
        "/usr/lib/llvm-*/lib",
        "/usr/lib64/llvm*/lib64",
        "/opt/homebrew/opt/llvm/lib",
        "/usr/local/opt/llvm/lib",
        "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/lib",
        "/Library/Developer/CommandLineTools/usr/lib",
        "C:/Program Files/LLVM/bin",
    ]:
        for folder in sorted(glob.glob(pattern), key=_version_key, reverse=True):
            add_path(folder)
    found = ctypes.util.find_library("clang")
    if found:
        out.append(found)
    return out


def _program(name: str) -> str | None:
    """Finds a program on the PATH, but none that sits in the current folder.

    Windows searches the current folder first, and a PATH may hold `.`. Such
    a find comes back as a relative path.
    """
    found = shutil.which(name)
    return found if found and os.path.isabs(found) else None


def _version_key(path: str) -> tuple:
    """Sorts folders such as llvm-9 and llvm-19 by their numbers."""
    return tuple(int(n) for n in re.findall(r"\d+", path))


class Lib:
    """Holds the loaded libclang and wraps the calls that the walker makes."""

    def __init__(self) -> None:
        """Loads the first libclang that `candidates` names and binds its functions."""
        tried: list[str] = []
        #: The path of the library that loaded.
        self.path = ""
        #: The loaded library.
        self.dll = None
        #: The path of each file of the current unit, by its handle.
        self._names: dict[int, str] = {}
        for path in candidates():
            if os.path.sep in path or "/" in path:
                if not os.path.exists(path):
                    continue
            tried.append(path)
            try:
                dll = ctypes.CDLL(path)
            except OSError:
                continue
            if not hasattr(dll, "clang_CXXMethod_isExplicit"):
                continue
            self.dll, self.path = dll, path
            break
        if self.dll is None:
            raise LibclangError(
                "found no libclang of LLVM 17 or later (tried " + (", ".join(tried) or "nothing") + "); install LLVM, "
                "or name the library with the variable ACU_LIBCLANG"
            )
        for name, args, res in _FUNCTIONS:
            fn = getattr(self.dll, name)
            fn.argtypes = args
            fn.restype = res
        #: The visitor that collects children, kept alive for the C side.
        self._visit = VISITOR(_collect)

    def text(self, s: CXString) -> str:
        """Turns a CXString into Python text and frees it."""
        raw = self.dll.clang_getCString(s)
        out = raw.decode("utf-8", "replace") if raw else ""
        self.dll.clang_disposeString(s)
        return out

    def path_text(self, s: CXString) -> str:
        """Turns a CXString that holds a path into a Python path and frees it."""
        raw = self.dll.clang_getCString(s)
        out = os.fsdecode(raw) if raw else ""
        self.dll.clang_disposeString(s)
        return out

    def version(self) -> str:
        """Returns libclang's version text, such as "Debian clang version 19.1.7"."""
        return self.text(self.dll.clang_getClangVersion())

    def children(self, cursor: Cursor) -> list[Cursor]:
        """Returns a cursor's direct children, in source order."""
        out: list[Cursor] = []
        self.dll.clang_visitChildren(cursor, self._visit, out)
        return out

    def spelling(self, cursor: Cursor) -> str:
        """Returns a cursor's name as written."""
        return self.text(self.dll.clang_getCursorSpelling(cursor))

    def display_name(self, cursor: Cursor) -> str:
        """Returns a cursor's name with its template arguments or parameters."""
        return self.text(self.dll.clang_getCursorDisplayName(cursor))

    def usr(self, cursor: Cursor) -> str:
        """Returns the Unified Symbol Resolution: one key per entity across files."""
        return self.text(self.dll.clang_getCursorUSR(cursor))

    def is_null(self, cursor: Cursor) -> bool:
        """Reports whether a cursor points at nothing."""
        return bool(self.dll.clang_Cursor_isNull(cursor))

    def referenced(self, cursor: Cursor) -> Optional[Cursor]:
        """Returns the declaration that a reference or expression names, if any."""
        c = self.dll.clang_getCursorReferenced(cursor)
        return None if self.dll.clang_Cursor_isNull(c) else c

    def semantic_parent(self, cursor: Cursor) -> Optional[Cursor]:
        """Returns the declaration that semantically holds a cursor."""
        c = self.dll.clang_getCursorSemanticParent(cursor)
        return None if self.dll.clang_Cursor_isNull(c) else c

    def template_of(self, cursor: Cursor) -> Optional[Cursor]:
        """Returns the template that a specialization or instance comes from."""
        c = self.dll.clang_getSpecializedCursorTemplate(cursor)
        return None if self.dll.clang_Cursor_isNull(c) else c

    def is_definition(self, cursor: Cursor) -> bool:
        """Reports whether a cursor defines its entity, with a body or members."""
        return bool(self.dll.clang_isCursorDefinition(cursor))

    def _loc(self, loc: CXSourceLocation) -> tuple[str, int, int, int]:
        """Returns the file, line, column and offset where a location expands."""
        f = ctypes.c_void_p()
        line, col, off = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
        self.dll.clang_getExpansionLocation(loc, ctypes.byref(f), ctypes.byref(line), ctypes.byref(col), ctypes.byref(off))
        name = ""
        if f.value:
            name = self._names.get(f.value, "")
            if not name:
                name = self._names[f.value] = self.path_text(self.dll.clang_getFileName(f))
        return name, line.value, col.value, off.value

    def location(self, cursor: Cursor) -> tuple[str, int, int, int]:
        """Returns the file, line, column and offset of a cursor's name."""
        return self._loc(self.dll.clang_getCursorLocation(cursor))

    def extent(self, cursor: Cursor) -> tuple[tuple[str, int, int, int], tuple[str, int, int, int]]:
        """Returns where a cursor starts and where it ends."""
        r = self.dll.clang_getCursorExtent(cursor)
        return self._loc(self.dll.clang_getRangeStart(r)), self._loc(self.dll.clang_getRangeEnd(r))

    def type_spelling(self, cursor: Cursor) -> str:
        """Returns the type of a declaration, as written."""
        return self.text(self.dll.clang_getTypeSpelling(self.dll.clang_getCursorType(cursor)))

    def result_spelling(self, cursor: Cursor) -> str:
        """Returns the result type of a function, as written."""
        return self.text(self.dll.clang_getTypeSpelling(self.dll.clang_getCursorResultType(cursor)))

    def typedef_spelling(self, cursor: Cursor) -> str:
        """Returns the type underneath a typedef or alias, as written."""
        return self.text(self.dll.clang_getTypeSpelling(self.dll.clang_getTypedefDeclUnderlyingType(cursor)))

    def is_const_type(self, cursor: Cursor) -> bool:
        """Reports whether a declaration's type, or its array's elements, carry const."""
        t = self.dll.clang_getCursorType(cursor)
        for _ in range(8):
            if self.dll.clang_isConstQualifiedType(t):
                return True
            t = self.dll.clang_getArrayElementType(t)
            if t.kind == 0:
                return False
        return False

    def is_variadic(self, cursor: Cursor) -> bool:
        """Reports whether a function takes C's `...` after its parameters."""
        return bool(self.dll.clang_isFunctionTypeVariadic(self.dll.clang_getCursorType(cursor)))

    def record_of_type(self, cursor: Cursor) -> Optional[Cursor]:
        """Returns the class behind the type of a cursor, with aliases, pointers and references followed."""
        c = self.dll.clang_getTypeDeclaration(self._class_type(cursor))
        # The kinds from 70 to 73 stand for "no declaration".
        return None if self.dll.clang_Cursor_isNull(c) or 70 <= c.kind <= 73 else c

    def _class_type(self, cursor: Cursor) -> CXType:
        """Returns the canonical type of a cursor, with pointers and references followed."""
        t = self.dll.clang_getCanonicalType(self.dll.clang_getCursorType(cursor))
        for _ in range(4):
            pointee = self.dll.clang_getPointeeType(t)
            if pointee.kind == 0:
                break
            t = pointee
        return t

    def template_arguments(self, cursor: Cursor) -> tuple[str, ...]:
        """Returns the template arguments of a cursor's class type, in canonical spelling.

        Defaults count, and a template parameter reads as `type-parameter-0-0`.
        An argument that is no type, such as a number, reads as "".
        """
        t = self._class_type(cursor)
        out = []
        for i in range(self.dll.clang_Type_getNumTemplateArguments(t)):
            argument = self.dll.clang_Type_getTemplateArgumentAsType(t, i)
            out.append(self.text(self.dll.clang_getTypeSpelling(argument)) if argument.kind else "")
        return tuple(out)

    def raw_comment(self, cursor: Cursor) -> tuple[str, str, int]:
        """Returns the doc comment that Clang attaches to a declaration, and its file and offset.

        The comment keeps its markers. It may sit at another declaration of
        the same entity.
        """
        text = self.text(self.dll.clang_Cursor_getRawCommentText(cursor))
        if not text:
            return "", "", 0
        name, _, _, off = self._loc(self.dll.clang_getRangeStart(self.dll.clang_Cursor_getCommentRange(cursor)))
        return text, name, off

    def overridden(self, cursor: Cursor) -> list[Cursor]:
        """Returns the methods that a method overrides directly."""
        ptr = ctypes.POINTER(Cursor)()
        n = ctypes.c_uint()
        self.dll.clang_getOverriddenCursors(cursor, ctypes.byref(ptr), ctypes.byref(n))
        out = [Cursor.from_buffer_copy(ptr[i]) for i in range(n.value)]
        if n.value:
            self.dll.clang_disposeOverriddenCursors(ptr)
        return out

    def overloads(self, cursor: Cursor) -> list[Cursor]:
        """Returns the candidates of an overloaded name that Clang could not pick from."""
        return [self.dll.clang_getOverloadedDecl(cursor, i) for i in range(self.dll.clang_getNumOverloadedDecls(cursor))]

    def included_file(self, cursor: Cursor) -> str:
        """Returns the path of the file that an #include brings in, or ""."""
        f = self.dll.clang_getIncludedFile(cursor)
        return self.path_text(self.dll.clang_getFileName(f)) if f else ""

    def parse(self, index: int, path: str, args: list[str]) -> tuple[int, list[ClangError]]:
        """Parses one file with the given compiler flags.

        It returns the translation unit and the errors. The unit
        stays 0 when libclang could not parse at all.
        """
        self._names = {}
        argv = (ctypes.c_char_p * len(args))(*[os.fsencode(a) for a in args])
        tu = ctypes.c_void_p()
        options = TU_DETAILED_PREPROCESSING_RECORD | TU_KEEP_GOING
        # os.fsencode keeps a path's bytes, also when they form no UTF-8.
        err = self.dll.clang_parseTranslationUnit2(index, os.fsencode(path), argv, len(args), None, 0, options, ctypes.byref(tu))
        if err or not tu.value:
            return 0, [ClangError(f"libclang could not parse it (error {err})")]
        errors = []
        for i in range(self.dll.clang_getNumDiagnostics(tu)):
            d = self.dll.clang_getDiagnostic(tu, i)
            if self.dll.clang_getDiagnosticSeverity(d) >= SEVERITY_ERROR:
                # An error may sit in a header, so its place comes from Clang.
                file, line, _, _ = self._loc(self.dll.clang_getDiagnosticLocation(d))
                errors.append(ClangError(self.text(self.dll.clang_formatDiagnostic(d, 0)), file, line))
            self.dll.clang_disposeDiagnostic(d)
        return tu.value, errors

    def __getattr__(self, name: str) -> Callable:
        """Passes any other clang_ call through to the library."""
        return getattr(self.dll, name)


def _collect(cursor: Cursor, parent: Cursor, out: list) -> int:
    """Appends each child to the list that clang_visitChildren passes along."""
    out.append(Cursor.from_buffer_copy(cursor))
    return CHILD_VISIT_CONTINUE
