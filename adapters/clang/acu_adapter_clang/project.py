"""Finds the files of a C++ project and the compiler flags of each file.

The flags come from `compile_commands.json`, which CMake, Bear and other
build tools write. Without it, they come from the request's options
`includeDirs`, `defines`, `std` and `flags`, and the adapter's notes say that
the map may fall short. The adapter runs no build tool.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

from .globs import matches

#: File extensions of C++ source files: each one forms a translation unit.
SOURCE_EXTENSIONS = {".cc", ".cpp", ".cxx", ".c++", ".C"}

#: File extensions of headers, which other files include.
HEADER_EXTENSIONS = {".h", ".hh", ".hpp", ".hxx", ".h++", ".inl", ".ipp", ".tpp", ".tcc"}

#: Test files, when the request names none: the folders and names that
#: GoogleTest, Catch2 and doctest projects use.
DEFAULT_TESTS = ["**/test/**", "**/tests/**", "**/*_test.*", "**/*-test.*", "**/*_unittest.*", "**/test_*.*"]

#: Folders that the adapter never enters: build output and tool folders.
SKIP_DIRS = {"build", "node_modules", "_deps", "CMakeFiles"}

#: Flags of a compile command that the adapter keeps: they change what the
#: code means. Each entry holds the flag and whether its value may follow as
#: the next argument.
KEEP_FLAGS = [
    ("-I", True),
    ("-isystem", True),
    ("-iquote", True),
    ("-idirafter", True),
    ("-D", True),
    ("-U", True),
    ("-include", True),
    ("-imacros", True),
    ("-std=", False),
    ("--std=", False),
    ("-std", True),
    ("--sysroot", True),
    ("-isysroot", True),
    ("-target", True),
    ("--target=", False),
    ("-fms-extensions", False),
    ("-fno-exceptions", False),
    ("-fno-rtti", False),
    ("-fchar8_t", False),
    ("-fno-char8_t", False),
    ("-pthread", False),
]


@dataclass
class Unit:
    """Holds one file to parse and the flags to parse it with."""

    #: The absolute path of the file.
    path: str
    #: The flags for libclang, the working folder included.
    args: list[str]
    #: True when the flags came from compile_commands.json.
    from_database: bool


@dataclass
class Project:
    """Holds the files that the adapter reads, and how to parse them."""

    #: The absolute repository root.
    repo_root: str
    #: The absolute folder to read.
    root: str
    #: The project's name, from CMakeLists.txt or the root folder.
    name: str
    #: Every file in scope that the map shows, as absolute paths.
    mapped: set[str] = field(default_factory=set)
    #: Every test file in scope, as absolute paths.
    tests: set[str] = field(default_factory=set)
    #: The translation units to parse, in order.
    units: list[Unit] = field(default_factory=list)
    #: The fallback flags, for headers that no unit includes.
    fallback: list[str] = field(default_factory=list)
    #: The compilation database that the adapter read, relative to the root.
    database: Optional[str] = None
    #: Problems to report in the notes.
    problems: list[str] = field(default_factory=list)

    def rel(self, path: str) -> str:
        """Returns a path relative to the repository root, with forward slashes."""
        r = os.path.relpath(path, self.repo_root).replace(os.sep, "/")
        return "." if r == "" else r

    def in_scope(self, path: str) -> bool:
        """Reports whether a file is mapped or a test file."""
        return path in self.mapped or path in self.tests


def is_header(path: str) -> bool:
    """Reports whether a path names a header, or a file without an extension."""
    ext = os.path.splitext(path)[1]
    return ext in HEADER_EXTENSIONS or ext == ""


def project_name(root: str) -> str:
    """Reads the name from `project(...)` in CMakeLists.txt, else the folder's name."""
    try:
        with open(os.path.join(root, "CMakeLists.txt"), encoding="utf-8", errors="replace") as f:
            text = f.read()
        m = re.search(r"^\s*project\s*\(\s*([A-Za-z0-9_.+-]+)", text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1)
    except OSError:
        pass
    return os.path.basename(os.path.normpath(root))


def build(repo_root: str, root: str, include: list[str], exclude: list[str], tests: list[str], options: dict) -> Project:
    """Lists the files in scope and the translation units to parse."""
    p = Project(repo_root=repo_root, root=root, name=project_name(root))
    test_globs = tests or DEFAULT_TESTS
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS and not d.startswith("cmake-build-"))
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1]
            if ext not in SOURCE_EXTENSIONS and ext not in HEADER_EXTENSIONS:
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if include and not matches(rel, include):
                continue
            if exclude and matches(rel, exclude):
                continue
            if matches(rel, test_globs):
                p.tests.add(path)
            else:
                p.mapped.add(path)
    p.fallback = fallback_flags(root, options)
    entries = read_database(p, options)
    seen: set[str] = set()
    for entry in entries:
        if entry.path in seen or not p.in_scope(entry.path):
            continue
        seen.add(entry.path)
        p.units.append(entry)
    for path in sorted(p.mapped | p.tests):
        if path in seen or os.path.splitext(path)[1] not in SOURCE_EXTENSIONS:
            continue
        seen.add(path)
        p.units.append(Unit(path=path, args=list(p.fallback), from_database=False))
    p.units.sort(key=lambda u: (u.path in p.tests, u.path))
    return p


def fallback_flags(root: str, options: dict) -> list[str]:
    """Builds the flags from the options, for files that no database names."""
    args = ["-x", "c++", "-std=" + str(options.get("std") or "c++17"), "-working-directory=" + root]
    for d in options.get("includeDirs") or []:
        args.append("-I" + os.path.normpath(os.path.join(root, d)))
    for d in options.get("defines") or []:
        args.append("-D" + str(d))
    args.extend(str(f) for f in options.get("flags") or [])
    return args


def read_database(p: Project, options: dict) -> list[Unit]:
    """Reads compile_commands.json from the root, or from the option `compileCommands`."""
    name = options.get("compileCommands")
    path = os.path.join(p.root, name) if name else os.path.join(p.root, "compile_commands.json")
    if os.path.isdir(path):
        path = os.path.join(path, "compile_commands.json")
    if not os.path.isfile(path):
        if name:
            p.problems.append(f"The option compileCommands names {name}, which holds no compile_commands.json; the adapter used includeDirs and defines instead.")
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as err:
        p.problems.append(f"compile_commands.json could not be read ({err}); the adapter used includeDirs and defines instead.")
        return []
    p.database = os.path.relpath(path, p.root).replace(os.sep, "/")
    base = os.path.dirname(path)
    out = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or "file" not in entry:
            continue
        directory = os.path.normpath(os.path.join(base, entry.get("directory") or "."))
        file = os.path.normpath(os.path.join(directory, entry["file"]))
        if "arguments" in entry:
            argv = [str(a) for a in entry["arguments"]]
        else:
            argv = shlex.split(str(entry.get("command", "")))
        args = ["-x", "c++", "-working-directory=" + directory] + keep_flags(argv[1:], directory)
        args.extend(str(f) for f in options.get("flags") or [])
        out.append(Unit(path=file, args=args, from_database=True))
    out.sort(key=lambda u: u.path)
    return out


def keep_flags(argv: list[str], directory: str) -> list[str]:
    """Keeps the flags that change what the code means, with absolute include folders."""
    out: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        for flag, takes_next in KEEP_FLAGS:
            if a == flag and takes_next and i + 1 < len(argv):
                value = argv[i + 1]
                i += 1
                out.extend(_absolute(flag, value, directory))
                break
            if a.startswith(flag) and (len(a) > len(flag) or not takes_next):
                if takes_next and flag.startswith("-") and not flag.endswith("="):
                    out.extend(_absolute(flag, a[len(flag) :], directory))
                else:
                    out.append(a)
                break
        i += 1
    return out


def _absolute(flag: str, value: str, directory: str) -> list[str]:
    """Joins a flag and its value, and makes an include folder absolute."""
    if flag in {"-I", "-isystem", "-iquote", "-idirafter", "-include", "-imacros", "--sysroot", "-isysroot"}:
        value = os.path.normpath(os.path.join(directory, value))
    if flag in {"-I", "-D", "-U"}:
        return [flag + value]
    if flag == "-std":
        return ["-std=" + value]
    return [flag, value]
