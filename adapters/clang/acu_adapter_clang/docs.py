"""Turns Doxygen comments into the data format's normal form.

A Doxygen comment holds Markdown and commands such as `\\brief` or `@param`.
The parser fills the doc's fields from the commands, and turns the rest into
blocks and the inline subset of docs/schema.md section 8.3. The data format
has no name of its own for this style, so the doc's `format` says
`markdown`, the language that Doxygen builds on.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

#: Resolves a name that a comment mentions to a symbol's ID.
Resolver = Callable[[str], Optional[str]]

#: The commands whose text fills one field of the doc.
_FIELDS = {
    "brief": "brief",
    "short": "brief",
    "details": "details",
    "param": "param",
    "tparam": "tparam",
    "return": "returns",
    "returns": "returns",
    "result": "returns",
    "retval": "retval",
    "throw": "throws",
    "throws": "throws",
    "exception": "throws",
    "exceptions": "throws",
    "see": "see",
    "sa": "see",
    "since": "since",
    "deprecated": "deprecated",
}

#: The commands that set a passage apart; each keeps its name as a tag.
_TAGS = {
    "attention",
    "author",
    "authors",
    "bug",
    "copyright",
    "date",
    "important",
    "invariant",
    "note",
    "post",
    "pre",
    "remark",
    "remarks",
    "test",
    "todo",
    "version",
    "warning",
}

#: The commands that describe a file, a page or a group, not a declaration.
_PLACES = {
    "addtogroup",
    "defgroup",
    "dir",
    "example",
    "file",
    "mainpage",
    "namespace",
    "page",
    "section",
    "subpage",
    "subsection",
    "weakgroup",
}

#: The commands whose line says nothing to a reader of the map.
_DROPPED = {
    "class",
    "cond",
    "def",
    "endcond",
    "endinternal",
    "enum",
    "fn",
    "headerfile",
    "hideinitializer",
    "image",
    "ingroup",
    "internal",
    "name",
    "nosubgrouping",
    "overload",
    "private",
    "protected",
    "public",
    "relates",
    "showinitializer",
    "struct",
    "tableofcontents",
    "typedef",
    "union",
    "var",
}

#: Matches a command at the start of a line.
_COMMAND = re.compile(r"^\s*[\\@](?P<name>[a-zA-Z]+)(?P<dir>\s*\[[a-z, ]+\])?(?=\s|$|\{)(?:\{[^}]*\})?[ \t]*(?P<rest>.*)$")
#: Matches the start of a passage that the parser keeps as written.
_VERBATIM = re.compile(r"^\s*[\\@](code|verbatim|dot|msc|startuml|f\[)(?:\{\.?(?P<lang>[\w+]*)[^}]*\})?\s*(?P<rest>.*)$")
#: The command that ends each such passage.
_VERBATIM_END = {"code": "endcode", "verbatim": "endverbatim", "dot": "enddot", "msc": "endmsc", "startuml": "enduml", "f[": "f]"}
#: Matches a Markdown fence.
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*\{?\.?(?P<lang>[\w+#-]*)")
#: Matches a list item: Markdown's markers and Doxygen's `\li`, `\arg` and `-#`.
_ITEM = re.compile(r"^(?P<indent>\s*)(?P<marker>[-*+]|\d+[.)]|-#|[\\@](?:li|arg))\s+(?P<text>.*)$")
#: Matches one piece of inline markup.
_INLINE = re.compile(
    r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)(?!`)"
    r"|[\\@](?P<cmd>c|p|a|e|em|b|ref|subpage|link|copybrief)\s+(?P<arg>\"[^\"]*\"|[^\s,;]+)(?:\s+\"(?P<label>[^\"]*)\")?"
    r"|\[(?P<text>[^\]\n]+)\]\((?P<url>[^)\s]+)(?:\s+\"[^\"]*\")?\)"
    r"|<(?P<auto>https?://[^>\s]+)>"
    r"|(?P<bare>https?://[^\s<>()]+[^\s<>().,;:!?'\"])"
    r"|</?(?P<tag>[a-zA-Z][a-zA-Z0-9]*)(?P<attrs>(?:\s[^<>]*)?)/?>"
    r"|(?<![\w*])\*\*(?P<strong>[^*\s](?:[^*]*[^*\s])?)\*\*(?![\w*])"
    r"|(?<![\w*])\*(?P<emph>[^*\s](?:[^*]*[^*\s])?)\*(?![\w*])"
    r"|(?<![\w_])__(?P<strong2>[^_\s](?:[^_]*[^_\s])?)__(?![\w_])"
    r"|(?<![\w_])_(?P<emph2>[^_\s](?:[^_]*[^_\s])?)_(?![\w_])"
    r"|(?<![\w:#])(?P<hash>#[A-Za-z_][\w:]*)(?:\(\))?"
    r"|(?<![\w:])(?P<name>(?:::)?[A-Za-z_]\w*(?:(?:::)~?[A-Za-z_]\w*)*)\(\)"
    r"|(?<![\w:])(?P<scoped>(?:::)?[A-Za-z_]\w*(?:::~?[A-Za-z_]\w*)+)"
    r"|[\\@](?P<esc>[\\@&$#<>%\".|:-])"
    r"|%(?P<nolink>[A-Za-z_][\w:]*)"
    r"|&(?P<entity>lt|gt|amp|quot|nbsp|apos|copy|ndash|mdash);"
)
#: The characters behind the HTML entities that the parser reads.
_ENTITIES = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "nbsp": " ", "apos": "'", "copy": "©", "ndash": "–", "mdash": "—"}


def strip_markers(comment: str) -> str:
    """Returns a comment's text without its markers."""
    out: list[str] = []
    in_block = False
    for i, line in enumerate(comment.replace("\r\n", "\n").split("\n")):
        text = line.strip() if not in_block else line.rstrip()
        if not in_block and re.match(r"//[/!]", text):
            text = re.sub(r"^//+[/!]?<?", "", text)
            out.append(text[1:] if text.startswith(" ") else text)
            continue
        if not in_block and text.startswith("/*"):
            in_block = True
            text = re.sub(r"^/\*[*!]*<?", "", text)
            closed = text.endswith("*/")
            text = re.sub(r"\**\*/$", "", text)
            out.append(text.strip())
            in_block = not closed
            continue
        if in_block:
            closed = text.endswith("*/")
            if closed:
                in_block = False
                text = re.sub(r"\s*\**\*/$", "", text)
            out.append(text)
            continue
        out.append(text)
    # The lines of a block may start with a column of stars.
    body = out[1:] if comment.lstrip().startswith("/*") else []
    if body:
        written = [x for x in body if x.strip()]
        if written and all(re.match(r"\s*\*(\s|$)", x) for x in written):
            body = [re.sub(r"^\s*\* ?", "", x) for x in body]
        else:
            body = _dedent(body)
        out = [out[0]] + body
    return "\n".join(_trim(out))


def places(raw: str) -> dict[str, str]:
    """Returns the commands of a comment that name a place, such as `file`, with their first line."""
    out: dict[str, str] = {}
    for line in raw.split("\n"):
        m = _COMMAND.match(line)
        if m and m.group("name") in _PLACES:
            out.setdefault(m.group("name"), m.group("rest").strip())
    return out


def describes_declaration(raw: str) -> bool:
    """Reports whether a comment describes the declaration below it.

    A comment about a file, a page or a group does not, and neither does a
    mark such as `@{`, which opens a group of members.
    """
    if re.fullmatch(r"\s*[\\@][{}]\s*", raw) or not raw.strip():
        return False
    first = next((n for n in places(raw) if n not in {"example", "section", "subsection", "subpage"}), None)
    return first is None and not re.match(r"\s*[\\@]name\b", raw)


def escape(text: str) -> str:
    """Escapes the characters that the inline subset treats as markup."""
    return re.sub(r"([\\`*\[\]])", r"\\\1", text)


def code_span(text: str) -> str:
    """Writes text as one code span of the inline subset."""
    text = re.sub(r"\s+", " ", text).strip().replace("`", "'")
    return "`" + text + "`" if text else ""


def link(label: str, target: str, resolve: Resolver) -> str:
    """Writes a link to a symbol, or a code span when no symbol has the name."""
    found = resolve(target)
    # The inline subset ends a link's target at the first ")".
    if found and ")" not in found:
        return "[" + escape(label) + "](sym:" + found + ")"
    return code_span(label)


def inline(text: str, resolve: Resolver) -> str:
    """Turns one stretch of Doxygen text into the inline subset."""
    text = re.sub(r"\s+", " ", text).strip()
    # \link name label\endlink holds its label between two commands.
    text = re.sub(r"[\\@]link\s+(\S+)\s+(.*?)\s*[\\@]endlink", lambda m: f'\\ref {m.group(1)} "{m.group(2)}"', text)
    text = re.sub(r"<a\s[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", r"[\2](\1)", text, flags=re.IGNORECASE)
    text = re.sub(r"<(code|tt)>(.*?)</\1>", lambda m: "`" + m.group(2).replace("`", "'") + "`", text, flags=re.IGNORECASE)
    text = re.sub(r"<(b|strong)>\s*(.*?)\s*</\1>", r"**\2**", text, flags=re.IGNORECASE)
    text = re.sub(r"<(i|em)>\s*(.*?)\s*</\1>", r"*\2*", text, flags=re.IGNORECASE)
    out: list[str] = []
    pos = 0
    for m in _INLINE.finditer(text):
        out.append(escape(text[pos : m.start()]))
        pos = m.end()
        out.append(_piece(m, resolve))
    out.append(escape(text[pos:]))
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _piece(m: re.Match[str], resolve: Resolver) -> str:
    """Writes one piece of inline markup in the inline subset."""
    if m.group("code") is not None:
        return code_span(m.group("code"))
    if m.group("cmd"):
        return _word_command(m, resolve)
    if m.group("url"):
        url = m.group("url")
        if url.startswith("#") or url.startswith("@ref"):
            return link(m.group("text"), url.lstrip("#"), resolve)
        return "[" + escape(m.group("text")) + "](" + url + ")" if re.match(r"https?://", url) else escape(m.group("text"))
    if m.group("auto") or m.group("bare"):
        url = m.group("auto") or m.group("bare")
        return "[" + escape(url) + "](" + url + ")"
    if m.group("tag"):
        # Unknown words between angle brackets read as text, such as <T>.
        known = m.group("tag").lower() in {"p", "br", "hr", "div", "span", "sub", "sup", "small", "center", "b", "i", "em", "strong", "code", "tt", "a", "img"}
        return " " if known else escape(m.group(0))
    strong, emph = m.group("strong") or m.group("strong2"), m.group("emph") or m.group("emph2")
    if strong:
        return "**" + escape(strong) + "**"
    if emph:
        return "*" + escape(emph) + "*"
    if m.group("hash"):
        name = m.group("hash")[1:].rstrip(":")
        return link(name, name, resolve) if resolve(name) else escape(m.group(0))
    if m.group("name") or m.group("scoped"):
        name = m.group("name") or m.group("scoped")
        return link(m.group(0), name, resolve) if resolve(name) else escape(m.group(0))
    if m.group("entity"):
        return escape(_ENTITIES[m.group("entity")])
    return escape(m.group("esc") or m.group("nolink") or "")


def _word_command(m: re.Match[str], resolve: Resolver) -> str:
    """Writes a command that marks the word after it, such as `\\c name`."""
    cmd, arg = m.group("cmd"), m.group("arg")
    tail = ""
    if not arg.startswith('"'):
        # The sentence's punctuation does not belong to the word.
        end = re.search(r"[.:!?)]+$", arg)
        if end and not arg.endswith("()") and not arg.endswith("::"):
            tail = arg[end.start() :]
            arg = arg[: end.start()]
    arg = arg.strip('"')
    label = m.group("label")
    if cmd in {"c", "p"}:
        text = code_span(arg)
    elif cmd in {"a", "e", "em"}:
        text = "*" + escape(arg) + "*" if arg else ""
    elif cmd == "b":
        text = "**" + escape(arg) + "**" if arg else ""
    else:
        text = link(label or arg, arg, resolve)
        label = None
    if label is not None:
        tail += ' "' + label + '"'
    return text + escape(tail)


def first_sentence(text: str) -> str:
    """Returns the first sentence of a paragraph."""
    text = re.sub(r"\s+", " ", text).strip()
    for m in re.finditer(r"[.!?](?=\s|$)", text):
        before = text[: m.start()]
        if re.search(r"(\be\.g|\bi\.e|\betc|\bvs|\bcf|\bNo)$", before, re.IGNORECASE) and m.end() < len(text):
            continue
        if before.count("`") % 2:
            continue
        return text[: m.end()]
    return text


def _dedent(lines: list[str]) -> list[str]:
    """Removes the indent that every written line shares."""
    widths = [len(x) - len(x.lstrip()) for x in lines if x.strip()]
    cut = min(widths) if widths else 0
    return [x[cut:] if x.strip() else "" for x in lines]


def _trim(lines: list[str]) -> list[str]:
    """Drops blank lines at both ends."""
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


class _Section:
    """Holds the lines of one command, or of the text before the first one."""

    def __init__(self, name: str, argument: str = "") -> None:
        """Starts an empty section."""
        #: The command's name; "" for running text.
        self.name = name
        #: The command's first word, for a command that takes one.
        self.argument = argument
        #: The lines of its text.
        self.lines: list[str] = []


def _sections(raw: str) -> list[_Section]:
    """Splits a comment into its commands, and keeps code passages whole."""
    out = [_Section("")]
    until: Optional[str] = None
    fence = ""
    for line in raw.split("\n"):
        if until is not None:
            out[-1].lines.append(line)
            if until in line:
                until = None
            continue
        if fence:
            out[-1].lines.append(line)
            if line.strip().startswith(fence):
                fence = ""
            continue
        opened = _VERBATIM.match(line)
        if opened:
            end = _VERBATIM_END[opened.group(1)]
            out[-1].lines.append(line)
            if not re.search(r"[\\@]" + re.escape(end), line):
                until = end
            continue
        fenced = _FENCE.match(line)
        if fenced:
            fence = fenced.group(1)
            out[-1].lines.append(line)
            continue
        m = _COMMAND.match(line)
        name = m.group("name") if m else ""
        if m is None or not (name in _FIELDS or name in _TAGS or name in _PLACES or name in _DROPPED or name in {"par", "copydoc", "copydetails"}):
            if not line.strip() and out[-1].name and out[-1].name != "details" and any(x.strip() for x in out[-1].lines):
                # A blank line ends a command's paragraph; running text
                # follows, but an indented passage still belongs to it.
                out[-1].lines.append(line)
                out.append(_Section("after"))
                continue
            out[-1].lines.append(line)
            continue
        rest = m.group("rest")
        argument = ""
        if name in {"param", "tparam", "retval", "throw", "throws", "exception", "exceptions"}:
            word = re.match(r"((?:[\w.:~<>*&]|\[\]|,\s*(?=[\w.]+\s))+)\s*(.*)$", rest)
            if word:
                argument, rest = word.group(1), word.group(2)
        section = _Section(name, argument)
        section.lines.append(rest)
        out.append(section)
    return out


def _blocks(lines: list[str], resolve: Resolver) -> list[dict]:
    """Turns running text into blocks."""
    out: list[dict] = []
    para: list[str] = []

    def flush() -> None:
        """Ends the paragraph."""
        text = inline("\n".join(para), resolve)
        para.clear()
        if text:
            out.append({"type": "paragraph", "text": text})

    def code(body: list[str], language: str) -> None:
        """Adds a block of code."""
        flush()
        block: dict = {"type": "code", "code": "\n".join(_trim(_dedent(body)))}
        if language:
            block["language"] = language
        if block["code"]:
            out.append(block)

    i = 0
    while i < len(lines):
        line = lines[i]
        opened = _VERBATIM.match(line)
        fenced = _FENCE.match(line)
        if opened:
            end = re.compile(r"[\\@]" + re.escape(_VERBATIM_END[opened.group(1)]))
            body = [opened.group("rest")] if opened.group("rest") else []
            if body and end.search(body[0]):
                body = [end.split(body[0])[0]]
            else:
                i += 1
                while i < len(lines) and not end.search(lines[i]):
                    body.append(lines[i])
                    i += 1
            i += 1
            language = (opened.group("lang") or "cpp") if opened.group(1) == "code" else ""
            code(body, language)
            continue
        if fenced:
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fenced.group(1)):
                body.append(lines[i])
                i += 1
            i += 1
            code(body, fenced.group("lang") or "cpp")
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        heading = re.match(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*$", line)
        if heading:
            flush()
            out.append({"type": "heading", "level": len(heading.group(1)), "text": inline(heading.group(2), resolve)})
            i += 1
            continue
        if not para and re.match(r"^( {4,}|\t)", line) and not _ITEM.match(line):
            body = []
            while i < len(lines) and (not lines[i].strip() or re.match(r"^( {4,}|\t)", lines[i])):
                body.append(lines[i])
                i += 1
            code(body, "cpp")
            continue
        if re.match(r"^\s{0,3}>\s?", line) and not para:
            body = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                body.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append({"type": "quote", "text": inline("\n".join(body), resolve)})
            continue
        item = _ITEM.match(line)
        if item:
            flush()
            i = _list(lines, i, out, resolve)
            continue
        para.append(line)
        i += 1
    flush()
    return out


def _list(lines: list[str], i: int, out: list[dict], resolve: Resolver) -> int:
    """Reads one list, nested items included, and returns the line after it."""
    first = _ITEM.match(lines[i])
    assert first is not None
    ordered = first.group("marker")[0].isdigit() or first.group("marker") == "-#"
    items: list[list[str]] = []
    while i < len(lines):
        m = _ITEM.match(lines[i])
        if m:
            items.append([m.group("text")])
        elif lines[i].strip():
            items[-1].append(lines[i].strip())
        elif i + 1 < len(lines) and _ITEM.match(lines[i + 1]):
            pass
        else:
            break
        i += 1
    out.append({"type": "list", "ordered": ordered, "items": [inline("\n".join(x), resolve) for x in items]})
    return i


def _joined(section: _Section, resolve: Resolver) -> str:
    """Returns a section's text as one inline text."""
    parts = []
    for b in _blocks(section.lines, resolve):
        if b["type"] == "list":
            parts.append("; ".join(b["items"]))
        elif b["type"] == "code":
            parts.append(code_span(b["code"]))
        else:
            parts.append(b["text"])
    return " ".join(p for p in parts if p)


def parse(raw: str, resolve: Resolver) -> dict:
    """Turns a comment without its markers into one doc object."""
    doc: dict = {"raw": raw, "format": "markdown", "summary": "", "description": []}
    params: dict[str, str] = {}
    type_params: dict[str, str] = {}
    returns: list[str] = []
    values: list[str] = []
    throws: list[dict] = []
    see: list[str] = []
    tags: list[dict] = []
    brief = ""
    blocks: list[dict] = []
    for s in _sections(raw):
        kind = _FIELDS.get(s.name)
        if s.name in _DROPPED:
            continue
        if s.name in _PLACES:
            # The first line names the place; its title, for a page or group.
            title = re.sub(r"^\S+\s*", "", s.lines[0]).strip() if s.name not in {"mainpage"} else s.lines[0].strip()
            if title and s.name not in {"file", "dir", "namespace", "example"}:
                blocks.append({"type": "heading", "level": 1, "text": inline(title, resolve)})
            blocks.extend(_blocks(s.lines[1:], resolve))
        elif s.name in {"", "after", "details"}:
            blocks.extend(_blocks(s.lines, resolve))
        elif s.name in {"copydoc", "copydetails"}:
            target = s.lines[0].strip()
            blocks.append({"type": "paragraph", "text": "See " + link(target, re.sub(r"\(.*$", "", target), resolve) + "."})
        elif s.name == "par":
            title = s.lines[0].strip()
            if title:
                blocks.append({"type": "heading", "level": 3, "text": inline(title, resolve)})
            blocks.extend(_blocks(s.lines[1:], resolve))
        elif kind == "brief":
            brief = " ".join(x for x in (brief, _joined(s, resolve)) if x)
        elif kind in {"param", "tparam"}:
            into = params if kind == "param" else type_params
            for name in re.split(r"\s*,\s*", s.argument):
                if name:
                    into[name] = _joined(s, resolve)
        elif kind == "returns":
            returns.append(_joined(s, resolve))
        elif kind == "retval":
            values.append(code_span(s.argument) + ": " + _joined(s, resolve))
        elif kind == "throws":
            throws.append({"type": s.argument, "text": _joined(s, resolve)})
        elif kind == "see":
            see.extend(_see(s, resolve))
        elif kind == "since":
            doc["since"] = " ".join(" ".join(s.lines).split())
        elif kind == "deprecated":
            doc["deprecated"] = _joined(s, resolve)
        elif s.name in _TAGS:
            tags.append({"name": s.name, "text": _joined(s, resolve)})
    if brief:
        blocks.insert(0, {"type": "paragraph", "text": brief})
    doc["description"] = blocks
    lead = brief or next((b["text"] for b in blocks if b["type"] == "paragraph"), "")
    doc["summary"] = first_sentence(lead)
    if params:
        doc["params"] = params
    if type_params:
        doc["typeParams"] = type_params
    text = "; ".join(x for x in returns + values if x)
    if text:
        doc["returns"] = text
    if throws:
        doc["throws"] = throws
    if see:
        doc["seeAlso"] = see
    if tags:
        doc["tags"] = tags
    return doc


def _see(section: _Section, resolve: Resolver) -> list[str]:
    """Reads the names after `\\see`, with commas between them, or one line of text."""
    text = " ".join(" ".join(section.lines).split())
    names = [n.strip().rstrip(".") for n in re.split(r",(?![^(]*\))", text)]
    if names and all(re.fullmatch(r"[\w:~#]+(\([^)]*\))?", n) for n in names):
        return [link(n.lstrip("#"), re.sub(r"\(.*$", "", n.lstrip("#")), resolve) for n in names]
    out = inline(text, resolve)
    return [out] if out else []
