"""Reads C++ source text where libclang gives no answer.

libclang gives the offsets of each declaration, but not its header as
written, a macro's comment, or the name that a dependent call spells. The
functions here take those from the text. They know strings, characters,
comments and brackets, and nothing else of the language.
"""

from __future__ import annotations

import re
from typing import Iterator

#: Matches one piece of text that the scanner takes whole: a raw string, a
#: comment, a string or a character. A quote inside a number separates digits.
_PIECE = re.compile(
    r'(?P<raw>\b(?:u8|[uUL])?R"(?P<tag>[^()\\\s]{0,16})\(.*?\)(?P=tag)")'
    r"|(?P<comment>//(?:\\\r?\n|[^\n])*|/\*.*?(?:\*/|\Z))"
    r"|(?P<number>\b\d[\w']*)"
    r'|(?P<string>"(?:\\.|[^"\\\n])*")'
    r"|(?P<char>'(?:\\.|[^'\\\n])*')",
    re.DOTALL,
)

#: Matches one doc comment: a block, or a run of `///` or `//!` lines.
_DOC_BLOCK = re.compile(r"/\*(?:\*(?![*/])|!)|//(?:/(?!/)|!)")

#: The closing bracket of each opening bracket.
_CLOSE = {"(": ")", "[": "]", "{": "}"}


def pieces(text: str) -> Iterator[tuple[int, str, str]]:
    """Yields the text in order as (offset, kind, text).

    The kind says `code` for one character of code, or names the piece:
    raw, comment, number, string or char.
    """
    pos = 0
    for m in _PIECE.finditer(text):
        for i in range(pos, m.start()):
            yield i, "code", text[i]
        yield m.start(), m.lastgroup if m.lastgroup != "tag" else "raw", m.group(0)
        pos = m.end()
    for i in range(pos, len(text)):
        yield i, "code", text[i]


def without_places(text: str) -> str:
    """Drops the machine's path that Clang adds to a type without a name.

    `struct (unnamed at /home/me/a.cpp:3:1)` becomes `struct (unnamed)`, and
    `(lambda at /home/me/a.cpp:5:12)` becomes `(lambda)`.
    """
    return re.sub(r"\((unnamed|anonymous|lambda)( \w+)? at .*?:\d+:\d+\)", r"(\1\2)", text)


def one_line(text: str) -> str:
    """Returns code on one line, without its comments."""
    out = []
    for _, kind, t in pieces(text.replace("\\\r\n", " ").replace("\\\n", " ")):
        out.append(" " if kind == "comment" or (kind == "code" and t.isspace()) else t)
    joined = "".join(out)
    # Keep the spaces inside strings; join every other run of spaces.
    parts = re.split(r'("(?:\\.|[^"\\\n])*")', joined)
    return "".join(p if i % 2 else re.sub(r"\s+", " ", p) for i, p in enumerate(parts)).strip()


def template_arguments(text: str) -> str:
    """Returns the `<...>` that starts the text, on one line, or ""."""
    start = len(text) - len(text.lstrip())
    if text[start : start + 1] != "<":
        return ""
    angle = depth = 0
    previous = ""
    for i, kind, t in pieces(text):
        if i < start or kind != "code":
            continue
        if t in "([{":
            depth += 1
        elif t in ")]}":
            depth -= 1
        elif t == "<" and depth == 0:
            angle += 1
        elif t == ">" and depth == 0 and previous != "-":
            angle -= 1
            if angle == 0:
                return one_line(text[start : i + 1])
        elif t in ";" and depth <= 0:
            return ""
        previous = t
    return ""


def header(text: str, name_end: int, stop: int) -> str:
    """Returns a function's header as written, on one line, without its body.

    `text` starts where the declaration starts, and `name_end` gives the
    offset right after the function's name. The header ends before the body,
    the member initializers of a constructor, or the final semicolon, and
    else at the offset `stop`.
    """
    depth = 0
    seen_params = False
    end = stop
    for i, kind, t in pieces(text[name_end:]):
        if kind != "code":
            continue
        if t in "([":
            depth += 1
        elif t in ")]":
            depth -= 1
            if depth == 0 and t == ")":
                seen_params = True
        elif t == "{":
            if depth == 0:
                end = name_end + i
                break
            depth += 1
        elif t == "}":
            depth -= 1
        elif depth == 0 and t == ";":
            end = name_end + i
            break
        elif depth == 0 and seen_params and t == ":":
            around = text[name_end + i - 1 : name_end + i + 2]
            if "::" not in around:
                end = name_end + i
                break
    out = one_line(text[:end])
    return re.sub(r"\s*\btry$", "", out).strip()


def value_after(text: str) -> str:
    """Returns the initializer of a declaration, after `=` or inside braces, or ""."""
    depth = 0
    for i, kind, t in pieces(text):
        if kind != "code":
            continue
        if t == "=" and depth == 0:
            return cut(one_line(text[i + 1 :]))
        if t == "{" and depth == 0:
            inner = text[i + 1 :].rstrip()
            return cut(one_line(inner[:-1] if inner.endswith("}") else inner))
        if t in "([{<":
            depth += 1
        elif t in ")]}>":
            depth -= 1
    return ""


def cut(value: str) -> str:
    """Cuts a constant's value to 80 characters."""
    return value if len(value) <= 80 else value[:79] + "…"


def include_guard(text: str) -> str:
    """Returns the macro that guards a header against a second #include, or "".

    The guard forms the first two directives of the file: `#ifndef NAME` (or
    `#if !defined(NAME)`) and `#define NAME`.
    """
    code = "".join(t if kind != "comment" else " " for _, kind, t in pieces(text))
    directives = re.finditer(r"^[ \t]*#[ \t]*(.*)$", code, re.MULTILINE)
    first, second = next(directives, None), next(directives, None)
    if first is None or second is None:
        return ""
    test = re.fullmatch(r"(?:ifndef\s+|if\s+!\s*defined\s*\(?\s*)(\w+)\s*\)?", first.group(1).strip())
    if test is None or not re.fullmatch(r"define\s+" + test.group(1) + r"(\s+1)?", second.group(1).strip()):
        return ""
    return test.group(1)


def comment_above(text: str, offset: int) -> str:
    """Returns the doc comment that ends on the line right above an offset, or ""."""
    start = text.rfind("\n", 0, offset) + 1
    lines = text[:start].split("\n")
    lines.pop()
    found: list[str] = []
    while lines and re.match(r"\s*//[/!]", lines[-1]):
        found.insert(0, lines.pop().strip())
    if found:
        return "\n".join(found)
    if not lines or not lines[-1].rstrip().endswith("*/"):
        return ""
    end = len("\n".join(lines).rstrip())
    begin = text.rfind("/*", 0, end)
    block = text[begin:end]
    return block if re.match(r"/\*(\*(?!/)|!)", block) else ""


def doc_comments(text: str) -> Iterator[str]:
    """Yields each doc comment of a file, with its markers; a run of line comments counts as one."""
    run: list[str] = []
    last_end = -1
    for i, kind, t in pieces(text):
        if kind != "comment" or not _DOC_BLOCK.match(t):
            continue
        line = t.startswith("//")
        if run and not (line and text[last_end:i].strip() == "" and text.count("\n", last_end, i) <= 1):
            yield "\n".join(run)
            run = []
        if line:
            run.append(t)
            last_end = i + len(t)
        else:
            yield t
    if run:
        yield "\n".join(run)


def last_name(text: str) -> str:
    """Returns the last name of an expression such as `cache.template get<T>`, or ""."""
    text = one_line(text)
    while text.endswith(">"):
        depth = 0
        for i in range(len(text) - 1, -1, -1):
            depth += {">": 1, "<": -1}.get(text[i], 0)
            if depth == 0:
                break
        else:
            return ""
        text = text[:i].rstrip()
    m = re.search(r"[A-Za-z_]\w*$", text)
    return m.group(0) if m else ""


def attributes(text: str) -> list[str]:
    """Returns the `[[...]]` attributes in a text, as written, on one line each."""
    return [one_line(m) for m in re.findall(r"\[\[.*?\]\]", text, re.DOTALL)]


def macro_arguments(text: str) -> list[str]:
    """Returns the arguments of the macro call that starts the text, on one line each."""
    begin = text.find("(")
    if begin < 0:
        return []
    out: list[str] = []
    depth = 0
    mark = begin + 1
    for i, kind, t in pieces(text):
        if i < begin or kind != "code":
            continue
        if t in _CLOSE:
            depth += 1
        elif t in _CLOSE.values():
            depth -= 1
            if depth == 0:
                out.append(one_line(text[mark:i]))
                return [a for a in out if a]
        elif t == "," and depth == 1:
            out.append(one_line(text[mark:i]))
            mark = i + 1
    return []
