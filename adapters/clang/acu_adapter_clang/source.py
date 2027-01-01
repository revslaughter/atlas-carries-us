"""Reads C++ source text where libclang gives no answer.

libclang gives the offsets of each declaration, but not its header as
written, a macro's comment, or the name that a dependent call spells. The
functions here take those from the text. They know strings, characters,
comments and brackets, and nothing else of the language.
"""

from __future__ import annotations

import re
from typing import Iterator, Optional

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

#: A byte order mark, as text and as the three characters that stand for its bytes.
_BOMS = ("\ufeff", "\xef\xbb\xbf")

#: Matches one token of a canonical template argument.
_TOKEN = re.compile(r"(?:type|value|template)-parameter-\d+-\d+|\w+|::|&&|\.\.\.|\S")

#: Matches the canonical spelling of a bare template parameter: a type, a
#: value or a template. `_tokens` spells the name of an array's size this way.
PARAMETER = re.compile(r"(?:type|value|template)-parameter-\d+-\d+|extent-parameter-\w+")

#: The words that qualify a type.
_CV = ("const", "volatile")

#: The most tokens and parameters of an argument that the matcher follows.
_MOST_TOKENS, _MOST_PARAMETERS = 4000, 64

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


def without_mark(text: str) -> str:
    """Drops the byte order mark that may start a file."""
    for mark in _BOMS:
        text = text.removeprefix(mark)
    return text


def readable_patterns(written: str, canonical: tuple[str, ...]) -> tuple[str, ...]:
    """Blanks each canonical argument of a specialization that lost a condition.

    `void_t<T>` reads as `void` in canonical spelling, which would fit every
    use. Such an argument becomes "", which `arguments_fit` cannot tell.
    """
    parts: list[str] = []
    depth = mark = 0
    inner = written[1:-1]
    for i, kind, t in pieces(inner):
        if kind != "code":
            continue
        depth += 1 if t in "<([{" else -1 if t in ">)]}" else 0
        if t == "," and depth == 0:
            parts.append(inner[mark:i])
            mark = i + 1
    parts.append(inner[mark:])
    out = list(canonical)
    for i, part in enumerate(parts[: len(out)]):
        if "<" in part and "<" not in out[i] and not PARAMETER.search(out[i]):
            out[i] = ""
    return tuple(out)


def arguments_fit(patterns: tuple[str, ...], arguments: tuple[str, ...]) -> Optional[bool]:
    """Reports whether a partial specialization's arguments fit the arguments of a use.

    Both come in canonical spelling. A parameter of the specialization stands
    for any text, the same one at each place. The answer is None when the
    text cannot tell, as for an argument that is no type or for
    `enable_if_t<...>`.
    """
    if len(patterns) != len(arguments):
        return None
    bound: dict[str, list[str]] = {}
    unsure = False
    # The plain patterns first: they bind the parameters of the others.
    for pattern, argument in sorted(zip(patterns, arguments), key=lambda p: _opaque(p[0])):
        if not pattern or not argument or _opaque(pattern):
            unsure = True
            continue
        wanted, given = _tokens(pattern), _TOKEN.findall(argument)
        # A value parameter has a number in one place and a name as an array's size.
        kinds = {t.split("-", 1)[0] for t in wanted if PARAMETER.fullmatch(t)}
        if {"value", "extent"} <= kinds:
            unsure = True
        elif max(len(wanted), len(given)) > _MOST_TOKENS or sum(map(bool, map(PARAMETER.fullmatch, wanted))) > _MOST_PARAMETERS:
            unsure = True
        elif not _fit(wanted, given, bound):
            # A template parameter may take a template with defaults.
            if not (_qualified_behind(wanted, given) or ("template" in kinds and "<" in given)):
                return False
            unsure = True
    return None if unsure else True


def _opaque(pattern: str) -> bool:
    """Reports whether a pattern computes a type from a parameter, which the text cannot follow."""
    computed = pattern.startswith("typename ") or "decltype" in pattern or ">::" in pattern
    return computed and PARAMETER.search(pattern) is not None


def _tokens(pattern: str) -> list[str]:
    """Splits a specialization's argument into tokens, with each named size of an array as a parameter."""
    out = _TOKEN.findall(pattern)
    for i in range(1, len(out) - 1):
        if out[i - 1] == "[" and out[i + 1] == "]" and out[i].isidentifier():
            out[i] = "extent-parameter-" + out[i]
    return out


def _qualifiers(tokens: list[str], at: int) -> list[str]:
    """Returns the run of `const` and `volatile` that starts at a position."""
    end = at
    while end < len(tokens) and tokens[end] in _CV:
        end += 1
    return tokens[at:end]


def _qualified_behind(pattern: list[str], argument: list[str]) -> bool:
    """Reports whether `const T` meets a pointer that is itself const, which the text writes the other way round."""
    return any(t in _CV for t in pattern) and any(a == "*" and b in _CV for a, b in zip(argument, argument[1:]))


def _fit(pattern: list[str], argument: list[str], bound: dict[str, list[str]]) -> bool:
    """Matches the tokens of one pattern against the tokens of one argument, and binds the parameters."""
    # A loop takes the plain tokens, so only a parameter costs a level of recursion.
    at = 0
    while at < len(pattern) and not PARAMETER.fullmatch(pattern[at]):
        # `volatile T` takes `const volatile U`, and T keeps the `const`.
        wanted = _qualifiers(pattern, at)
        if wanted and PARAMETER.fullmatch("".join(pattern[at + len(wanted) : at + len(wanted) + 1])):
            given = _qualifiers(argument, at)
            if set(wanted) <= set(given):
                rest = [q for q in given if q not in wanted]
                argument = argument[:at] + wanted + rest + argument[at + len(given) :]
        if at >= len(argument) or argument[at] != pattern[at]:
            return False
        at += 1
    if at == len(pattern):
        return at == len(argument)
    head, rest, argument = pattern[at], pattern[at + 1 :], argument[at:]
    qualified = at > 0 and pattern[at - 1] in _CV
    pack = rest[:1] == ["..."]
    if pack:
        rest = rest[1:]
    depth = 0
    for end in range(len(argument) + 1):
        if end:
            token = argument[end - 1]
            # `const T` qualifies T itself, so T is no pointer, reference or function.
            if qualified and depth == 0 and (token in ("*", "&", "&&") or token == "(" and argument[end : end + 1][:1] not in (["anonymous"], ["lambda"], ["unnamed"])):
                return False
            depth += 1 if token in ("<", "(", "[") else -1 if token in (">", ")", "]") else 0
            if depth < 0 or depth == 0 and token == "," and not pack:
                return False
        if depth or not (end or pack):
            continue
        taken = argument[:end]
        # A template parameter takes the name of a template, not a qualified type.
        if head.startswith("template") and taken and (taken[0] in _CV or taken[-1] in (*_CV, "*", "&", "&&")):
            continue
        if bound.get(head, taken) != taken:
            continue
        trial = {**bound, head: taken}
        if _fit(rest, argument[end:], trial):
            bound.update(trial)
            return True
    return False


def constrains(text: str) -> bool:
    """Reports whether the text of a template's head holds a constraint that no cursor may show.

    That is a `requires` clause, or a concept in front of `auto`.
    """
    code = one_line(text)
    return re.search(r"\brequires\b|(?:\b(?!(?:const|volatile)\b)\w+|(?<!-)>)\s+(?:auto\b|decltype\s*\(\s*auto\b)", code) is not None


def type_name(text: str) -> str:
    """Returns a class's name as a base or a qualifier writes it, without spaces.

    The words in front and the namespaces around the name go.
    """
    text = re.sub(r"^\s*((public|protected|private|virtual|typename)\s+)+", "", one_line(text))
    text = re.sub(r"\s+", "", text)
    return re.sub(r"^(::)?(\w+::)*", "", text)


def qualifier(text: str) -> str:
    """Returns what stands in front of the last `::` of an expression, outside brackets, or ""."""
    depth = 0
    text = one_line(text)
    for i in range(len(text) - 1, 0, -1):
        depth += 1 if text[i] in ">)]" else -1 if text[i] in "<([" else 0
        if depth == 0 and text[i - 1 : i + 1] == "::":
            return text[: i - 1].strip()
    return ""


def include_guard(text: str) -> str:
    """Returns the macro that guards a header against a second #include, or "".

    The guard forms the first two directives of the file: `#ifndef NAME` (or
    `#if !defined(NAME)`) and `#define NAME`.
    """
    code = "".join(t if kind != "comment" else " " for _, kind, t in pieces(without_mark(text)))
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
    lines = without_mark(text[:start]).split("\n")
    lines.pop()
    found: list[str] = []
    while lines and re.match(r"\s*//[/!]", lines[-1]):
        found.insert(0, lines.pop().strip())
    if found:
        return "\n".join(found)
    if not lines or not lines[-1].rstrip().endswith("*/"):
        return ""
    above = "\n".join(lines).rstrip()
    block = above[above.rfind("/*") :]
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
