// Turns a Swift doc comment, written in Markdown with DocC's callouts, into
// the data format's normal form: blocks, the inline subset, and the fields
// for parameters, results, errors and other callouts.

import Foundation

/// Finds the ID of the symbol that a DocC link such as ``Library/borrow(_:for:)``
/// names, or nil.
typealias LinkResolver = (String) -> String?

/// The callouts that DocC knows, apart from Parameter(s), Returns and
/// Throws. Each goes to `tags`, except SeeAlso and Since, which have fields
/// of their own.
private let calloutNames: Set<String> = [
  "attention", "author", "authors", "bug", "complexity", "copyright", "date", "experiment",
  "important", "invariant", "mutatingvariant", "nonmutatingvariant", "note", "postcondition",
  "precondition", "remark", "remarks", "requires", "seealso", "since", "tip", "todo", "version",
  "warning",
]

/// Escapes the characters that the inline subset treats as markup.
func escapeInline(_ text: String) -> String {
  var out = ""
  for c in text {
    if c == "\\" || c == "`" || c == "*" || c == "[" || c == "]" { out.append("\\") }
    out.append(c)
  }
  return out
}

/// Writes text as one code span of the inline subset.
func codeSpan(_ text: String) -> String {
  "`" + text.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "`", with: "\\`") + "`"
}

/// Returns the first sentence of a paragraph of Markdown.
func firstSentence(_ text: String) -> String {
  let flat = text.split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == "\t" }).joined(separator: " ")
  let chars = Array(flat)
  var ticks = 0
  for (i, c) in chars.enumerated() {
    if c == "`" { ticks += 1 }
    guard c == "." || c == "!" || c == "?" else { continue }
    guard i + 1 == chars.count || chars[i + 1] == " " else { continue }
    if ticks % 2 == 1 { continue }
    let lastWord = String(chars[..<i]).split(separator: " ").last.map { $0.lowercased() } ?? ""
    if ["e.g", "i.e", "etc", "vs", "cf"].contains(lastWord) { continue }
    return String(chars[...i])
  }
  return flat
}

/// Turns one stretch of Markdown into the inline subset. DocC symbol links
/// become `sym:` links when `resolve` finds them, and code spans otherwise.
func inlineMarkdown(_ text: String, resolve: LinkResolver) -> String {
  let chars = Array(text.split(whereSeparator: { $0 == "\n" }).map { $0.trimmingCharacters(in: .whitespaces) }.joined(separator: " "))
  var out = ""
  var plain = ""
  var i = 0

  /// Moves the plain text so far to `out`, escaped.
  func flush() {
    out += escapeInline(plain)
    plain = ""
  }

  /// Returns the index of `close` at or after `from`, or nil.
  func find(_ close: [Character], from: Int) -> Int? {
    var j = from
    while j + close.count <= chars.count {
      if Array(chars[j..<(j + close.count)]) == close { return j }
      j += 1
    }
    return nil
  }

  while i < chars.count {
    let c = chars[i]
    if c == "\\", i + 1 < chars.count, !chars[i + 1].isLetter, !chars[i + 1].isNumber, chars[i + 1] != " " {
      plain.append(chars[i + 1])
      i += 2
    } else if c == "`" {
      var n = 0
      while i + n < chars.count && chars[i + n] == "`" { n += 1 }
      let fence = [Character](repeating: "`", count: n)
      if let end = find(fence, from: i + n) {
        let inner = String(chars[(i + n)..<end]).trimmingCharacters(in: .whitespaces)
        flush()
        if n == 2 {
          let label = linkLabel(inner)
          if let id = resolve(inner) {
            out += "[" + escapeInline(label) + "](sym:" + id + ")"
          } else {
            out += codeSpan(label)
          }
        } else {
          out += codeSpan(inner)
        }
        i = end + n
      } else {
        plain += String(fence)
        i += n
      }
    } else if c == "[", let close = find(["]", "("], from: i + 1), let end = find([")"], from: close + 2) {
      let label = String(chars[(i + 1)..<close])
      let url = String(chars[(close + 2)..<end]).trimmingCharacters(in: .whitespaces)
      flush()
      let shown = inlineMarkdown(label, resolve: resolve)
      if url.hasPrefix("http://") || url.hasPrefix("https://") {
        out += "[" + shown + "](" + url + ")"
      } else if url.hasPrefix("doc:"), let id = resolve(String(url.dropFirst(4))) {
        out += "[" + shown + "](sym:" + id + ")"
      } else {
        out += shown
      }
      i = end + 1
    } else if c == "<", let end = find([">"], from: i + 1), String(chars[(i + 1)..<end]).hasPrefix("doc:") {
      let target = String(chars[(i + 5)..<end])
      flush()
      if let id = resolve(target) {
        out += "[" + escapeInline(linkLabel(target)) + "](sym:" + id + ")"
      } else {
        out += escapeInline(linkLabel(target))
      }
      i = end + 1
    } else if c == "<", let end = find([">"], from: i + 1), String(chars[(i + 1)..<end]).hasPrefix("http") {
      let url = String(chars[(i + 1)..<end])
      flush()
      out += "[" + escapeInline(url) + "](" + url + ")"
      i = end + 1
    } else if c == "*" || c == "_", i + 1 < chars.count, chars[i + 1] == c, let end = find([c, c], from: i + 2), end > i + 2 {
      flush()
      out += "**" + inlineMarkdown(String(chars[(i + 2)..<end]), resolve: resolve) + "**"
      i = end + 2
    } else if c == "*" || c == "_", i + 1 < chars.count, chars[i + 1] != " ", c == "*" || i == 0 || !chars[i - 1].isLetter,
      let end = find([c], from: i + 1), end > i + 1, chars[end - 1] != " ",
      c == "*" || end + 1 == chars.count || !chars[end + 1].isLetter
    {
      flush()
      out += "*" + inlineMarkdown(String(chars[(i + 1)..<end]), resolve: resolve) + "*"
      i = end + 1
    } else {
      plain.append(c)
      i += 1
    }
  }
  flush()
  return out
}

/// Returns the text that DocC shows for a symbol link: its last path
/// component, without a disambiguation suffix.
func linkLabel(_ target: String) -> String {
  let last = target.split(separator: "/").last.map(String.init) ?? target
  return stripDisambiguation(last)
}

/// Drops DocC's disambiguation suffix from one path component, such as
/// `-swift.method` or `-3h8k1`.
func stripDisambiguation(_ component: String) -> String {
  guard let dash = component.lastIndex(of: "-"), dash != component.startIndex else { return component }
  let suffix = component[component.index(after: dash)...]
  if suffix.hasPrefix("swift.")
    || (suffix.count <= 6 && suffix.allSatisfy { $0.isLetter || $0.isNumber } && !component[..<dash].hasSuffix("("))
  {
    if component[..<dash].contains(where: { $0.isLetter || $0 == ")" }) {
      return String(component[..<dash])
    }
  }
  return component
}

/// Holds one callout that the normaliser lifted out of a doc.
private struct Callout {
  /// The callout's name, as written, such as `Note`.
  var name: String
  /// The parameter's name, for `Parameter x:`.
  var argument: String?
  /// The text after the colon, with its continuation lines.
  var text: String
  /// The nested items, for `Parameters:`.
  var items: [(String, String)]
}

/// Returns the indent of a line, in spaces.
private func indentOf(_ line: String) -> Int {
  line.prefix { $0 == " " || $0 == "\t" }.count
}

/// Matches a list item: its marker and its text, or nil.
private func listItem(_ line: String) -> (ordered: Bool, text: String)? {
  let t = line.trimmingCharacters(in: .whitespaces)
  if let first = t.first, "-*+".contains(first), t.dropFirst().first == " " {
    return (false, String(t.dropFirst(2)).trimmingCharacters(in: .whitespaces))
  }
  let digits = t.prefix { $0.isNumber }
  if !digits.isEmpty, t.count > digits.count + 1 {
    let rest = t.dropFirst(digits.count)
    if let m = rest.first, m == "." || m == ")", rest.dropFirst().first == " " {
      return (true, String(rest.dropFirst(2)).trimmingCharacters(in: .whitespaces))
    }
  }
  return nil
}

/// Splits `Name: text` or `Parameter name: text` into its parts, when the
/// name is a DocC callout.
private func calloutHead(_ text: String) -> (name: String, argument: String?, rest: String)? {
  guard let colon = text.firstIndex(of: ":") else { return nil }
  let head = text[..<colon].trimmingCharacters(in: .whitespaces)
  let rest = text[text.index(after: colon)...].trimmingCharacters(in: .whitespaces)
  let words = head.split(separator: " ")
  guard let first = words.first else { return nil }
  let key = words.joined().lowercased()
  if first.lowercased() == "parameter", words.count == 2 {
    return ("Parameter", String(words[1]), rest)
  }
  if words.count == 1, ["parameters", "returns", "throws"].contains(key) {
    return (String(first), nil, rest)
  }
  if calloutNames.contains(key) {
    return (head, nil, rest)
  }
  return nil
}

/// Lifts DocC's callouts out of a doc's lines, and returns the other lines.
private func liftCallouts(_ lines: [String]) -> ([String], [Callout]) {
  var body: [String] = []
  var callouts: [Callout] = []
  var i = 0
  var inFence = false
  while i < lines.count {
    let line = lines[i]
    let trimmed = line.trimmingCharacters(in: .whitespaces)
    if trimmed.hasPrefix("```") || trimmed.hasPrefix("~~~") { inFence.toggle() }
    guard !inFence, indentOf(line) < 2, let item = listItem(line), !item.ordered, let head = calloutHead(item.text) else {
      body.append(line)
      i += 1
      continue
    }
    var callout = Callout(name: head.name, argument: head.argument, text: head.rest, items: [])
    let base = indentOf(line)
    i += 1
    while i < lines.count, !lines[i].trimmingCharacters(in: .whitespaces).isEmpty, indentOf(lines[i]) > base {
      let inner = lines[i]
      if callout.name.lowercased() == "parameters", let sub = listItem(inner), let colon = sub.text.firstIndex(of: ":") {
        let name = sub.text[..<colon].trimmingCharacters(in: .whitespaces)
        callout.items.append((name, sub.text[sub.text.index(after: colon)...].trimmingCharacters(in: .whitespaces)))
      } else if callout.name.lowercased() == "parameters", !callout.items.isEmpty {
        callout.items[callout.items.count - 1].1 += " " + inner.trimmingCharacters(in: .whitespaces)
      } else {
        callout.text += " " + inner.trimmingCharacters(in: .whitespaces)
      }
      i += 1
    }
    callouts.append(callout)
  }
  return (body, callouts)
}

/// Splits Markdown lines into the data format's blocks.
private func blocks(_ lines: [String], resolve: LinkResolver) -> (blocks: [JSON], first: String?) {
  var out: [JSON] = []
  var firstParagraph: String?
  var paragraph: [String] = []
  var i = 0

  /// Closes the paragraph so far.
  func endParagraph() {
    guard !paragraph.isEmpty else { return }
    let text = paragraph.joined(separator: "\n")
    if out.isEmpty && firstParagraph == nil { firstParagraph = text }
    out.append(.object([("type", .string("paragraph")), ("text", .string(inlineMarkdown(text, resolve: resolve)))]))
    paragraph = []
  }

  while i < lines.count {
    let line = lines[i]
    let trimmed = line.trimmingCharacters(in: .whitespaces)
    if trimmed.isEmpty {
      endParagraph()
      i += 1
    } else if trimmed.hasPrefix("```") || trimmed.hasPrefix("~~~") {
      endParagraph()
      let fence = String(trimmed.prefix(3))
      let language = trimmed.dropFirst(3).trimmingCharacters(in: .whitespaces)
      let indent = indentOf(line)
      var code: [String] = []
      i += 1
      while i < lines.count, !lines[i].trimmingCharacters(in: .whitespaces).hasPrefix(fence) {
        code.append(String(lines[i].dropFirst(min(indent, indentOf(lines[i])))))
        i += 1
      }
      i += 1
      var block = ObjectBuilder()
      block.set("type", "code")
      block.set("code", code.joined(separator: "\n"))
      block.setNonEmpty("language", language)
      out.append(block.json)
    } else if paragraph.isEmpty, indentOf(line) >= 4 {
      var code: [String] = []
      while i < lines.count, lines[i].trimmingCharacters(in: .whitespaces).isEmpty || indentOf(lines[i]) >= 4 {
        code.append(String(lines[i].dropFirst(min(4, indentOf(lines[i])))))
        i += 1
      }
      while let last = code.last, last.trimmingCharacters(in: .whitespaces).isEmpty { code.removeLast() }
      out.append(.object([("type", .string("code")), ("code", .string(code.joined(separator: "\n")))]))
    } else if trimmed.hasPrefix("#") {
      endParagraph()
      let level = trimmed.prefix { $0 == "#" }.count
      let text = trimmed.dropFirst(level).trimmingCharacters(in: .whitespaces)
      out.append(
        .object([("type", .string("heading")), ("level", .int(min(level, 6))), ("text", .string(inlineMarkdown(text, resolve: resolve)))]))
      i += 1
    } else if trimmed.hasPrefix(">") {
      endParagraph()
      var quote: [String] = []
      while i < lines.count, lines[i].trimmingCharacters(in: .whitespaces).hasPrefix(">") {
        quote.append(String(lines[i].trimmingCharacters(in: .whitespaces).dropFirst()).trimmingCharacters(in: .whitespaces))
        i += 1
      }
      out.append(.object([("type", .string("quote")), ("text", .string(inlineMarkdown(quote.joined(separator: "\n"), resolve: resolve)))]))
    } else if let first = listItem(line), paragraph.isEmpty || !first.ordered {
      endParagraph()
      var items: [String] = [first.text]
      let base = indentOf(line)
      i += 1
      while i < lines.count {
        let next = lines[i]
        if next.trimmingCharacters(in: .whitespaces).isEmpty { break }
        if indentOf(next) <= base + 1, let item = listItem(next), item.ordered == first.ordered {
          items.append(item.text)
        } else if indentOf(next) > base || listItem(next) == nil {
          let text = listItem(next)?.text ?? next.trimmingCharacters(in: .whitespaces)
          items[items.count - 1] += " " + text
        } else {
          break
        }
        i += 1
      }
      out.append(
        .object([
          ("type", .string("list")), ("ordered", .bool(first.ordered)),
          ("items", .array(items.map { .string(inlineMarkdown($0, resolve: resolve)) })),
        ]))
    } else if trimmed.hasPrefix("@") && (trimmed.hasSuffix("{") || trimmed.hasSuffix(")") || trimmed.hasSuffix("}")) {
      // A DocC directive, such as @Metadata { ... }, holds no prose.
      endParagraph()
      if trimmed.hasSuffix("{") {
        var depth = 1
        i += 1
        while i < lines.count, depth > 0 {
          depth += lines[i].filter { $0 == "{" }.count - lines[i].filter { $0 == "}" }.count
          i += 1
        }
      } else {
        i += 1
      }
    } else {
      paragraph.append(trimmed)
      i += 1
    }
  }
  endParagraph()
  return (out, firstParagraph)
}

/// Normalises one doc comment. `raw` holds the comment without its
/// markers; `deprecated` holds the deprecation's message, when the
/// declaration carries one.
func normalizeDoc(_ raw: String, deprecated: String?, resolve: LinkResolver) -> JSON {
  let lines = raw.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
  let (body, callouts) = liftCallouts(lines)
  let (description, first) = blocks(body, resolve: resolve)
  var params: [(String, JSON)] = []
  var returns: String?
  var throwsList: [JSON] = []
  var seeAlso: [JSON] = []
  var since: String?
  var tags: [JSON] = []
  for c in callouts {
    switch c.name.lowercased() {
    case "parameter":
      params.append((c.argument ?? "", .string(inlineMarkdown(c.text, resolve: resolve))))
    case "parameters":
      for (name, text) in c.items {
        params.append((name, .string(inlineMarkdown(text, resolve: resolve))))
      }
    case "returns":
      returns = inlineMarkdown(c.text, resolve: resolve)
    case "throws":
      throwsList.append(.object([("text", .string(inlineMarkdown(c.text, resolve: resolve)))]))
    case "seealso":
      seeAlso.append(.string(inlineMarkdown(c.text, resolve: resolve)))
    case "since":
      since = c.text
    default:
      tags.append(.object([("name", .string(c.name)), ("text", .string(inlineMarkdown(c.text, resolve: resolve)))]))
    }
  }
  var doc = ObjectBuilder()
  doc.set("raw", raw)
  doc.set("format", "markdown")
  doc.set("summary", first.map { inlineMarkdown(firstSentence($0), resolve: resolve) } ?? "")
  doc.set("description", .array(description))
  if !params.isEmpty { doc.set("params", .object(params)) }
  doc.set("returns", returns)
  doc.set("throws", array: throwsList)
  doc.set("seeAlso", array: seeAlso)
  if let deprecated { doc.set("deprecated", inlineMarkdown(deprecated, resolve: resolve)) }
  doc.set("since", since)
  doc.set("tags", array: tags)
  return doc.json
}
