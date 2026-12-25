"""Finds the entry points of a C++ project.

The one built-in plugin, `cpp-main`, lists each program: a `main` function
at global scope, or one of its Windows forms.
"""

from __future__ import annotations

import posixpath
import re
from typing import Protocol

#: The names of the built-in plugins, sorted.
KNOWN = ["cpp-main"]

#: The functions that a program starts in.
MAIN_NAMES = {"main", "wmain", "WinMain", "wWinMain"}

#: Folder names that say nothing about a program's name.
_PLAIN_FOLDERS = {"", ".", "app", "apps", "bin", "cmd", "exe", "main", "source", "sources", "src"}


class UnknownPlugin(Exception):
    """Reports a request for a plugin that does not exist."""


class Program(Protocol):
    """Names what the plugin needs to know of a function."""

    #: The ID on the map.
    id: str
    #: The path of the defining file, relative to the repository root.
    path: str
    #: The path of the defining file, relative to the adapter's root.
    local: str
    #: The line where the function starts.
    line: int


def check(names: list[str]) -> None:
    """Refuses a request that names an unknown plugin."""
    for name in names:
        if name not in KNOWN:
            raise UnknownPlugin(f"the entry-point plugin {name!r} does not exist; use one of: {', '.join(KNOWN)}")


def program_name(local: str, project: str) -> str:
    """Names a program after its file, else its folder, else the project.

    `app/lendctl.cc` gives `lendctl`, and `tools/lendctl/main.cc` gives
    `lendctl` too. The build system knows the program's real name, but the
    adapter reads no build files.
    """
    stem = posixpath.basename(local).rsplit(".", 1)[0]
    if not re.fullmatch(r"w?(win)?main", stem, re.IGNORECASE):
        return stem
    folder = posixpath.basename(posixpath.dirname(local))
    return project if folder in _PLAIN_FOLDERS else folder


def cpp_main(programs: list[Program], project: str) -> list[dict]:
    """Writes one entry point per program."""
    out: list[dict] = []
    taken: set[str] = set()
    for p in sorted(programs, key=lambda p: (p.path, p.line)):
        name = program_name(p.local, project)
        entry_id = "cli:" + name
        if entry_id in taken:
            entry_id += f"@{p.path}:{p.line}"
        taken.add(entry_id)
        out.append(
            {
                "id": entry_id,
                "kind": "cli",
                "name": name,
                "handler": p.id,
                "registeredAt": {"path": p.path, "line": p.line},
                "plugin": "cpp-main",
            }
        )
    return out
