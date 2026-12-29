"""Runs the Clang adapter: protocol 1 on standard input, or flags by hand."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

from .extract import LIMITS, NAME, extract
from .libclang import Lib, LibclangError
from .plugins import KNOWN, UnknownPlugin

#: The text that ``-help`` prints after the flags.
EPILOG = "Plugins: " + ", ".join(KNOWN) + ".\n\nLimits:\n" + "\n".join(f"  {i}. {x}" for i, x in enumerate(LIMITS, 1))


def main(argv: list[str] | None = None) -> int:
    """Reads a request, runs the adapter and writes the document to standard output."""
    parser = argparse.ArgumentParser(
        prog=NAME,
        description="Reads C++ code and writes an Atlas Carries Us document. Without --root, it reads a protocol-1 request from standard input.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", help="the folder to read")
    parser.add_argument("--repo-root", help="the repository root; paths in the output start there (default: --root)")
    parser.add_argument("--include", action="append", default=[], help="a glob of files to read (repeatable)")
    parser.add_argument("--exclude", action="append", default=[], help="a glob of files to leave out (repeatable)")
    parser.add_argument("--tests", action="append", default=[], help="a glob of test files (repeatable)")
    parser.add_argument("--compile-commands", help="the compile_commands.json to read, or its folder (default: the root's)")
    parser.add_argument("--include-dir", action="append", default=[], help="a folder for #include, without a compile_commands.json (repeatable)")
    parser.add_argument("--define", action="append", default=[], help="a macro to define, as NAME or NAME=VALUE (repeatable)")
    parser.add_argument("--std", help="the language version without a compile_commands.json (default: c++20)")
    parser.add_argument("--plugin", action="append", default=[], help="an entry-point plugin to run (repeatable)")
    parser.add_argument("--out", help="write the document to this file instead of standard output")
    parser.add_argument("--libclang", action="store_true", help="load libclang, print its version and its file, and stop; acu doctor runs this")
    args = parser.parse_args(argv)
    if args.libclang:
        try:
            lib = Lib()
        except LibclangError as err:
            print(f"{NAME}: {err}.", file=sys.stderr)
            return 2
        print(f"{lib.version()} in {lib.path}")
        return 0
    if args.root:
        options = {"compileCommands": args.compile_commands, "includeDirs": args.include_dir, "defines": args.define, "std": args.std}
        request = {
            "protocol": 1,
            "root": args.root,
            "repoRoot": args.repo_root or args.root,
            "include": args.include,
            "exclude": args.exclude,
            "tests": args.tests,
            "options": {k: v for k, v in options.items() if v},
            "entryPoints": [{"plugin": p} for p in args.plugin],
        }
    else:
        try:
            request = json.load(sys.stdin)
        except ValueError as err:
            print(f"{NAME}: standard input holds no JSON request ({err}); pipe a protocol-1 request, or pass --root.", file=sys.stderr)
            return 2
    if not isinstance(request, dict) or request.get("protocol") != 1:
        got = request.get("protocol") if isinstance(request, dict) else None
        print(f"{NAME}: the request speaks protocol {got!r}; this adapter speaks protocol 1 only.", file=sys.stderr)
        return 2
    if not os.path.isdir(request.get("root") or ""):
        print(f"{NAME}: the root {request.get('root')!r} is no folder; name the folder that holds the code.", file=sys.stderr)
        return 2
    try:
        doc = extract(request)
    except (UnknownPlugin, LibclangError) as err:
        print(f"{NAME}: {err}.", file=sys.stderr)
        return 2
    doc["meta"]["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Bytes, so that the machine's locale changes nothing.
    data = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8", "replace")
    if args.out:
        with open(args.out, "wb") as f:
            f.write(data)
    else:
        sys.stdout.buffer.write(data)
    return 0


#: Runs the adapter when Python runs this module.
if __name__ == "__main__":
    sys.exit(main())
