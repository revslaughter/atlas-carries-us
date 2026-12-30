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

#: File extensions of headers that stand alone.
HEADER_EXTENSIONS = {".h", ".hh", ".hpp", ".hxx", ".h++", ".H"}

#: File extensions of parts that a header includes at its end. The adapter
#: maps them, but never parses one alone.
PART_EXTENSIONS = {".inl", ".ipp", ".tpp", ".tcc", ".txx"}

#: Test files, when the request names none: the folders and names that
#: GoogleTest, Catch2 and doctest projects use.
DEFAULT_TESTS = [
    "**/test/**",
    "**/tests/**",
    "**/*_test.*",
    "**/*-test.*",
    "**/*_tests.*",
    "**/*_unittest.*",
    "**/test_*.*",
]

#: Folders that the adapter never enters: build output and tool folders.
SKIP_DIRS = {"build", "node_modules", "_deps", "CMakeFiles"}

#: Flags with a path as their value, joined to the flag or after it.
PATH_FLAGS = ["-isystem", "-iquote", "-idirafter", "-isysroot", "-iframework", "--sysroot", "-I", "-F"]

#: Flags with a file as their value, always the next argument.
FILE_FLAGS = {"-include", "-imacros"}

#: Flags with another value, joined to the flag or after it.
VALUE_FLAGS = ["-D", "-U"]

#: Flags without a value that change what the code means.
PLAIN_FLAGS = {
    "-pthread",
    "-fopenmp",
    "-ffreestanding",
    "-fms-extensions",
    "-fms-compatibility",
    "-fexceptions",
    "-fno-exceptions",
    "-frtti",
    "-fno-rtti",
    "-fchar8_t",
    "-fno-char8_t",
    "-fshort-enums",
    "-fsigned-char",
    "-funsigned-char",
    "-fcoroutines",
    "-fconcepts",
    "-nostdinc",
    "-nostdinc++",
}

#: Matches the flags that hold their value after a sign and change what the
#: code means: the language version, the target and the processor.
JOINED_FLAG = re.compile(r"^(--?std=|--target=|-m(32|64|arch=|cpu=|sse|ssse|avx|fma|bmi|popcnt|aes))")

#: The options of the request that the adapter knows.
KNOWN_OPTIONS = {"compileCommands", "includeDirs", "defines", "std", "flags"}


@dataclass
class Unit:
    """Holds one file to parse and the flags to parse it with."""

    #: The absolute path of the file.
    path: str
    #: The flags for libclang, the working folder included.
    args: list[str]


@dataclass
class Project:
    """Holds the files that the adapter reads, and how to parse them.

    Every absolute path in it has its links resolved, so that one file has
    one path however Clang reached it.
    """

    #: The folder to read.
    root: str
    #: The root's path relative to the repository root, with forward slashes.
    prefix: str
    #: The project's name, from CMakeLists.txt or the root folder.
    name: str
    #: Every file in scope that the map shows.
    mapped: set[str] = field(default_factory=set)
    #: Every test file in scope.
    tests: set[str] = field(default_factory=set)
    #: The translation units to parse, in order.
    units: list[Unit] = field(default_factory=list)
    #: The units that compile_commands.json names, whatever their scope.
    database: list[Unit] = field(default_factory=list)
    #: The flags from the options, for a project without a database.
    fallback: list[str] = field(default_factory=list)
    #: Problems to report in the notes.
    problems: list[str] = field(default_factory=list)

    def local(self, path: str) -> str:
        """Returns a path relative to the root, with forward slashes."""
        return printable(os.path.relpath(path, self.root).replace(os.sep, "/"))

    def rel(self, path: str) -> str:
        """Returns a path relative to the repository root, with forward slashes."""
        return os.path.normpath(os.path.join(self.prefix, self.local(path))).replace(os.sep, "/")

    def in_scope(self, path: str) -> bool:
        """Reports whether a file is mapped or a test file."""
        return path in self.mapped or path in self.tests

    def under_root(self, path: str) -> bool:
        """Reports whether an absolute path leads to something under the root, mapped or not."""
        return any(p.startswith(os.path.join(self.root, "")) for p in (path, os.path.realpath(path)))

    def forces_outside(self, args: list[str]) -> bool:
        """Reports whether `-include` or `-imacros` among the flags names a file outside the root."""
        inside = os.path.join(self.root, "")
        return any(flag in FILE_FLAGS and not os.path.realpath(file).startswith(inside) for flag, file in zip(args, args[1:]))

    def flags_near(self, path: str) -> list[str]:
        """Returns the flags for a file that the database does not name.

        They come from the unit of the database that shares the most folders
        with the file, else from the options.
        """
        if not self.database:
            return list(self.fallback)
        parts = path.split(os.sep)

        def shared(unit: Unit) -> int:
            """Counts the leading folders that a unit shares with the file."""
            n = 0
            for a, b in zip(parts, unit.path.split(os.sep)):
                if a != b:
                    break
                n += 1
            return n

        return list(max(self.database, key=shared).args)


def printable(path: str) -> str:
    """Returns a path that JSON can hold, also when its bytes form no UTF-8."""
    return os.fsencode(path).decode("utf-8", "replace")


def is_header(path: str) -> bool:
    """Reports whether a path names a header that stands alone."""
    return os.path.splitext(path)[1] in HEADER_EXTENSIONS


def is_source(path: str) -> bool:
    """Reports whether a path names a C++ source file."""
    return os.path.splitext(path)[1] in SOURCE_EXTENSIONS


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
    return printable(os.path.basename(root)) or "project"


def build(repo_root: str, root: str, include: list[str], exclude: list[str], tests: list[str], options: dict) -> Project:
    """Lists the files in scope and the translation units to parse."""
    prefix = os.path.relpath(os.path.abspath(root), os.path.abspath(repo_root)).replace(os.sep, "/")
    real = os.path.realpath(root)
    p = Project(root=real, prefix=prefix, name=project_name(real))
    unknown = sorted(set(options) - KNOWN_OPTIONS)
    if unknown:
        p.problems.append(f"The adapter knows no option {', '.join(unknown)}; it knows {', '.join(sorted(KNOWN_OPTIONS))}.")
    list_files(p, include, exclude, tests or DEFAULT_TESTS)
    p.fallback = fallback_flags(p, options)
    p.database = read_database(p, options)
    seen: set[str] = set()
    for unit in p.database:
        if unit.path not in seen and p.in_scope(unit.path):
            seen.add(unit.path)
            p.units.append(unit)
    if p.database and not seen:
        p.problems.append(
            "compile_commands.json names no file of the project; a database from another machine or folder holds other paths. Write it again for this folder."
        )
    missing = 0
    for path in sorted(p.mapped | p.tests):
        if path in seen or not is_source(path):
            continue
        missing += 1
        p.units.append(Unit(path=path, args=p.flags_near(path)))
    if p.database and seen and missing:
        p.problems.append(f"compile_commands.json names no command for {missing} source files; the adapter read each with the flags of a file near it.")
    if not p.database:
        p.problems.append(
            "The adapter found no compile_commands.json, so the flags come from the options includeDirs, defines, std and flags; "
            "code that needs other flags reads wrong or not at all."
        )
    # Mapped files first, so that a header's facts come from the code's own
    # units and not from a test's.
    p.units.sort(key=lambda u: (u.path in p.tests, u.path))
    return p


def list_files(p: Project, include: list[str], exclude: list[str], tests: list[str]) -> None:
    """Fills the project's files: the mapped ones and the test files."""
    links: list[str] = []
    refused: list[str] = []
    c_files = 0

    def on_error(err: OSError) -> None:
        """Remembers a folder that the system refuses to list."""
        refused.append(p.local(str(err.filename)))

    for dirpath, dirnames, filenames in os.walk(p.root, onerror=on_error):
        keep = []
        for d in sorted(dirnames):
            if d.startswith(".") or d in SKIP_DIRS or d.startswith("cmake-build-"):
                continue
            if os.path.islink(os.path.join(dirpath, d)):
                links.append(p.local(os.path.join(dirpath, d)))
                continue
            keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1]
            path = os.path.join(dirpath, name)
            rel = p.local(path)
            if ext not in SOURCE_EXTENSIONS | HEADER_EXTENSIONS | PART_EXTENSIONS | {".c"}:
                continue
            if (include and not matches(rel, include)) or matches(rel, exclude):
                continue
            if ext == ".c":
                c_files += 1
                continue
            if os.path.islink(path):
                links.append(rel)
                continue
            if not os.access(path, os.R_OK):
                refused.append(rel)
                continue
            (p.tests if matches(rel, tests) else p.mapped).add(path)
    if links:
        p.problems.append("The adapter followed no links, so that no file counts twice; it left out " + some(sorted(links)) + ".")
    if refused:
        p.problems.append("The system refused to read " + some(sorted(refused)) + "; the map leaves it out.")
    if c_files:
        p.problems.append(f"The adapter reads C++ only; it left out {c_files} C files (.c).")


def some(names: list[str], limit: int = 5) -> str:
    """Joins the first names of a list and counts the rest."""
    text = ", ".join(names[:limit])
    return text if len(names) <= limit else f"{text} and {len(names) - limit} more"


def as_list(value: object) -> list:
    """Returns an option's list; a config may write one value without a list."""
    if value is None or value == "":
        return []
    return value if isinstance(value, list) else [value]


def fallback_flags(p: Project, options: dict) -> list[str]:
    """Builds the flags from the options, for files that no database names."""
    args = ["-std=" + str(options.get("std") or "c++20"), "-working-directory=" + p.root]
    for d in as_list(options.get("includeDirs")):
        args.append("-I" + os.path.normpath(os.path.join(p.root, str(d))))
    for d in as_list(options.get("defines")):
        args.append("-D" + str(d))
    return args + extra_flags(p, options, p.root)


def extra_flags(p: Project, options: dict, directory: str) -> list[str]:
    """Returns the option `flags`, without the flags that the adapter does not know.

    A flag such as `-fplugin=` makes Clang load a library. The option comes
    from a config file that may travel with the code under analysis, so it
    passes the same list as a compile command.
    """
    wanted = [str(f) for f in as_list(options.get("flags"))]
    kept = keep_flags(wanted, directory)
    if wanted and not kept:
        note = f"The adapter knows none of the flags in the option flags ({some(wanted)}); it kept none."
        if note not in p.problems:
            p.problems.append(note)
    return kept


def read_database(p: Project, options: dict) -> list[Unit]:
    """Reads compile_commands.json from the root, or from the option `compileCommands`."""
    name = options.get("compileCommands")
    path = os.path.join(p.root, str(name)) if name else os.path.join(p.root, "compile_commands.json")
    if os.path.isdir(path):
        path = os.path.join(path, "compile_commands.json")
    if not os.path.isfile(path):
        if name:
            p.problems.append(f"The option compileCommands names {name}, which holds no compile_commands.json.")
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError) as err:
        p.problems.append(f"The adapter could not read compile_commands.json ({err}).")
        return []
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            continue
        directory = os.path.normpath(os.path.join(base, str(entry.get("directory") or ".")))
        file = os.path.realpath(os.path.join(directory, entry["file"]))
        if not is_source(file):
            continue
        args = keep_flags(command_of(entry), directory) + ["-working-directory=" + directory]
        out.append(Unit(path=file, args=args + extra_flags(p, options, directory)))
    out.sort(key=lambda u: u.path)
    return out


def command_of(entry: dict) -> list[str]:
    """Returns the arguments of one entry of the database, without the compiler."""
    if isinstance(entry.get("arguments"), list):
        return [str(a) for a in entry["arguments"]][1:]
    text = str(entry.get("command") or "")
    try:
        # A Windows command holds backslashes in its paths, which the POSIX
        # rules would drop.
        argv = shlex.split(text, posix=os.name != "nt")
    except ValueError:
        argv = text.split()
    return [a.strip('"') if os.name == "nt" else a for a in argv][1:]


def keep_flags(argv: list[str], directory: str) -> list[str]:
    """Keeps the flags that change what the code means, with absolute paths.

    The list names what passes, so a flag that makes Clang load a plugin,
    read a precompiled header or write a file never reaches libclang.
    """
    # -Xclang hands the next argument to Clang's core; the flags that the
    # adapter keeps read the same without it.
    argv = [a for a in argv if a != "-Xclang"]
    out: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        i += 1
        following = argv[i] if i < len(argv) else None
        if a in FILE_FLAGS:
            if following is not None:
                i += 1
                file = os.path.normpath(os.path.join(directory, following))
                # A build tool writes some of these files, such as CMake's
                # header for precompiled headers. Without a build, they are
                # missing, and Clang would stop at once.
                if os.path.isfile(file):
                    out.extend([a, file])
            continue
        if a in {"-std", "-target"}:
            if following is not None:
                i += 1
                out.extend(["-std=" + following] if a == "-std" else ["--target=" + following])
            continue
        if a in PLAIN_FLAGS or JOINED_FLAG.match(a):
            out.append(a)
            continue
        flag = next((f for f in PATH_FLAGS + VALUE_FLAGS if a.startswith(f)), None)
        if flag is None:
            continue
        value = a[len(flag) :]
        if not value:
            if following is None:
                continue
            value = following
            i += 1
        if flag in VALUE_FLAGS:
            out.append(flag + value)
            continue
        value = value.removeprefix("=")
        out.extend([flag, os.path.normpath(os.path.join(directory, value))])
    return out
