// A small Swift lexer. The plugins read call arguments and attributes with
// it, and the adapter finds where each declaration ends. It knows strings,
// comments and brackets well enough for that; it parses nothing.

/// Names what a token holds.
enum TokenKind: Equatable {
  /// A name or a keyword, such as `get` or `struct`; backticks dropped.
  case identifier
  /// A string literal; `value` holds its text when it has no interpolation.
  case string
  /// A number.
  case number
  /// A bracket, a comma, a dot, a colon, or another sign.
  case punct
  /// `@` and the name after it, such as `@main`.
  case attribute
  /// A `#` and the name after it, such as `#expect`.
  case pound
}

/// Holds one token and where it starts.
struct Token: Equatable {
  /// What the token holds.
  var kind: TokenKind
  /// The token as written; a string keeps its quotes.
  var text: String
  /// The string's value, for a string without interpolation.
  var value: String?
  /// The line, counted from 1.
  var line: Int
  /// The column in bytes, counted from 1, as the index store counts.
  var column: Int
  /// The line where the token ends.
  var endLine: Int
  /// True when a line break or a comment with one comes before the token.
  var newlineBefore: Bool
}

/// Splits a Swift source file into tokens, and drops comments.
struct Lexer {
  /// The file's bytes.
  private let bytes: [UInt8]
  /// The read position.
  private var pos = 0
  /// The line of the read position.
  private var line = 1
  /// The byte offset where the current line starts.
  private var lineStart = 0
  /// True when a line break came since the last token.
  private var sawNewline = true

  /// Makes a lexer for a source text.
  init(_ text: String) {
    bytes = Array(text.utf8)
  }

  /// Returns every token of the text.
  static func tokens(_ text: String) -> [Token] {
    var lexer = Lexer(text)
    var out: [Token] = []
    while let t = lexer.next() {
      out.append(t)
    }
    return out
  }

  /// Returns the byte at an offset from the read position, or 0 at the end.
  private func peek(_ ahead: Int = 0) -> UInt8 {
    pos + ahead < bytes.count ? bytes[pos + ahead] : 0
  }

  /// Moves the read position by one byte, and counts lines.
  private mutating func advance() {
    if peek() == UInt8(ascii: "\n") {
      line += 1
      lineStart = pos + 1
      sawNewline = true
    }
    pos += 1
  }

  /// Reports whether a byte can start a name.
  private static func isIdentStart(_ b: UInt8) -> Bool {
    (b >= 0x41 && b <= 0x5A) || (b >= 0x61 && b <= 0x7A) || b == UInt8(ascii: "_") || b >= 0x80
  }

  /// Reports whether a byte can continue a name.
  private static func isIdentPart(_ b: UInt8) -> Bool {
    isIdentStart(b) || (b >= 0x30 && b <= 0x39)
  }

  /// Skips spaces and comments.
  private mutating func skipTrivia() {
    while pos < bytes.count {
      let b = peek()
      if b == UInt8(ascii: " ") || b == UInt8(ascii: "\t") || b == UInt8(ascii: "\n") || b == UInt8(ascii: "\r") {
        advance()
      } else if b == UInt8(ascii: "/") && peek(1) == UInt8(ascii: "/") {
        while pos < bytes.count && peek() != UInt8(ascii: "\n") { advance() }
      } else if b == UInt8(ascii: "/") && peek(1) == UInt8(ascii: "*") {
        var depth = 0
        repeat {
          if peek() == UInt8(ascii: "/") && peek(1) == UInt8(ascii: "*") {
            depth += 1
            advance()
            advance()
          } else if peek() == UInt8(ascii: "*") && peek(1) == UInt8(ascii: "/") {
            depth -= 1
            advance()
            advance()
          } else {
            advance()
          }
        } while depth > 0 && pos < bytes.count
      } else {
        return
      }
    }
  }

  /// Returns the next token, or nil at the end.
  mutating func next() -> Token? {
    skipTrivia()
    guard pos < bytes.count else { return nil }
    let start = pos
    let startLine = line
    let column = pos - lineStart + 1
    let newline = sawNewline
    sawNewline = false
    var kind = TokenKind.punct
    var value: String?
    let b = peek()
    if b == UInt8(ascii: "`") {
      advance()
      let nameStart = pos
      while pos < bytes.count && peek() != UInt8(ascii: "`") && peek() != UInt8(ascii: "\n") { advance() }
      let name = String(decoding: bytes[nameStart..<pos], as: UTF8.self)
      if peek() == UInt8(ascii: "`") { advance() }
      return Token(kind: .identifier, text: name, value: nil, line: startLine, column: column, endLine: line, newlineBefore: newline)
    } else if Lexer.isIdentStart(b) || (b == UInt8(ascii: "$") && Lexer.isIdentPart(peek(1))) {
      kind = .identifier
      advance()
      while Lexer.isIdentPart(peek()) { advance() }
    } else if b == UInt8(ascii: "@") && Lexer.isIdentStart(peek(1)) {
      kind = .attribute
      advance()
      while Lexer.isIdentPart(peek()) { advance() }
    } else if b == UInt8(ascii: "#") && Lexer.isIdentStart(peek(1)) {
      kind = .pound
      advance()
      while Lexer.isIdentPart(peek()) { advance() }
    } else if b >= 0x30 && b <= 0x39 {
      kind = .number
      while Lexer.isIdentPart(peek()) || peek() == UInt8(ascii: ".") && peek(1) >= 0x30 && peek(1) <= 0x39 { advance() }
    } else if b == UInt8(ascii: "\"") || (b == UInt8(ascii: "#") && (peek(1) == UInt8(ascii: "\"") || peek(1) == UInt8(ascii: "#"))) {
      kind = .string
      value = readString()
    } else {
      advance()
    }
    let text = String(decoding: bytes[start..<pos], as: UTF8.self)
    return Token(kind: kind, text: text, value: value, line: startLine, column: column, endLine: line, newlineBefore: newline)
  }

  /// Reads a string literal at the read position: plain, multi-line or raw.
  /// It returns the value, or nil when the string holds an interpolation.
  private mutating func readString() -> String? {
    var hashes = 0
    while peek() == UInt8(ascii: "#") {
      hashes += 1
      advance()
    }
    let multi = peek() == UInt8(ascii: "\"") && peek(1) == UInt8(ascii: "\"") && peek(2) == UInt8(ascii: "\"")
    let quotes = multi ? 3 : 1
    for _ in 0..<quotes { advance() }
    var value: [UInt8] = []
    var interpolated = false
    while pos < bytes.count {
      if closes(quotes: quotes, hashes: hashes) {
        for _ in 0..<(quotes + hashes) { advance() }
        break
      }
      let c = peek()
      if c == UInt8(ascii: "\n") && !multi { break }
      if c == UInt8(ascii: "\\") && hashesFollow(hashes, from: 1) {
        let e = peek(1 + hashes)
        if e == UInt8(ascii: "(") {
          interpolated = true
          for _ in 0...hashes { advance() }
          skipParens()
          continue
        }
        for _ in 0...hashes { advance() }
        switch e {
        case UInt8(ascii: "n"): value.append(UInt8(ascii: "\n"))
        case UInt8(ascii: "t"): value.append(UInt8(ascii: "\t"))
        case UInt8(ascii: "0"): value.append(0)
        default: value.append(e)
        }
        advance()
        continue
      }
      value.append(c)
      advance()
    }
    if interpolated { return nil }
    var text = String(decoding: value, as: UTF8.self)
    if multi {
      text = Lexer.dedentMultiline(text)
    }
    return text
  }

  /// Reports whether `count` hash signs follow the byte at `from`.
  private func hashesFollow(_ count: Int, from: Int) -> Bool {
    (0..<count).allSatisfy { peek(from + $0) == UInt8(ascii: "#") }
  }

  /// Reports whether the string closes at the read position.
  private func closes(quotes: Int, hashes: Int) -> Bool {
    (0..<quotes).allSatisfy { peek($0) == UInt8(ascii: "\"") } && hashesFollow(hashes, from: quotes)
  }

  /// Skips an interpolation's parentheses, with strings inside.
  private mutating func skipParens() {
    var depth = 0
    while pos < bytes.count {
      let c = peek()
      if c == UInt8(ascii: "(") {
        depth += 1
      } else if c == UInt8(ascii: ")") {
        depth -= 1
        if depth == 0 {
          advance()
          return
        }
      } else if c == UInt8(ascii: "\"") {
        _ = readString()
        continue
      }
      advance()
    }
  }

  /// Drops the first line break and the indent of the closing quotes from a
  /// multi-line string's value.
  static func dedentMultiline(_ text: String) -> String {
    var lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
    if let first = lines.first, first.allSatisfy({ $0 == " " || $0 == "\t" }) { lines.removeFirst() }
    guard let last = lines.last, last.allSatisfy({ $0 == " " || $0 == "\t" }) else {
      return lines.joined(separator: "\n")
    }
    lines.removeLast()
    let indent = last.count
    return lines.map { String($0.dropFirst(min(indent, $0.prefix { $0 == " " || $0 == "\t" }.count))) }.joined(separator: "\n")
  }
}

/// Holds a file's tokens, with lookups by position and by bracket.
struct TokenFile {
  /// The tokens, in order.
  let tokens: [Token]
  /// For each opening bracket's index, the index of its closing bracket.
  let partner: [Int: Int]
  /// The index of the token at each line and column.
  private let byPosition: [Int: Int]

  /// Splits a source text into tokens and pairs its brackets.
  init(_ text: String) {
    tokens = Lexer.tokens(text)
    var partner: [Int: Int] = [:]
    var stack: [Int] = []
    var byPosition: [Int: Int] = [:]
    for (i, t) in tokens.enumerated() {
      byPosition[TokenFile.key(t.line, t.column)] = i
      guard t.kind == .punct else { continue }
      switch t.text {
      case "(", "[", "{": stack.append(i)
      case ")", "]", "}":
        if let open = stack.popLast() {
          partner[open] = i
          partner[i] = open
        }
      default: break
      }
    }
    self.partner = partner
    self.byPosition = byPosition
  }

  /// Packs a line and a column into one key.
  private static func key(_ line: Int, _ column: Int) -> Int { line * 100_000 + column }

  /// Returns the index of the token that starts at a line and column.
  func index(line: Int, column: Int) -> Int? {
    byPosition[TokenFile.key(line, column)]
  }

  /// Returns the index of the first token on or after a line.
  func firstIndex(onOrAfter line: Int) -> Int? {
    var lo = 0
    var hi = tokens.count
    while lo < hi {
      let mid = (lo + hi) / 2
      if tokens[mid].line < line { lo = mid + 1 } else { hi = mid }
    }
    return lo < tokens.count ? lo : nil
  }

  /// Returns the token at an index, or nil past either end.
  subscript(safe i: Int) -> Token? {
    i >= 0 && i < tokens.count ? tokens[i] : nil
  }

  /// Returns the source text of tokens `from` through `to`, with one space
  /// between tokens that the source keeps apart.
  func text(_ from: Int, _ to: Int, source: [Substring]) -> String {
    guard from <= to, from >= 0, to < tokens.count else { return "" }
    var out = ""
    for i in from...to {
      let t = tokens[i]
      if i > from {
        let p = tokens[i - 1]
        let gap = p.endLine != t.line || p.column + p.text.utf8.count < t.column
        if gap && !(p.kind == .punct && ["(", "[", "."].contains(p.text))
          && !(t.kind == .punct && [")", "]", ",", ".", ":"].contains(t.text))
        {
          out += " "
        }
      }
      out += t.text
    }
    return out
  }

  /// Returns the line where the declaration that starts at token `start`
  /// ends: the closing brace of its body, or the end of its statement.
  func declarationEnd(from start: Int) -> Int {
    var i = start
    var last = tokens[start].endLine
    while i < tokens.count {
      let t = tokens[i]
      if i > start && t.newlineBefore && !continuesStatement(i) {
        return last
      }
      if t.kind == .punct, t.text == "(" || t.text == "[" {
        guard let close = partner[i] else { return t.endLine }
        last = tokens[close].endLine
        i = close + 1
        continue
      }
      if t.kind == .punct, t.text == "{" {
        guard let close = partner[i] else { return t.endLine }
        return tokens[close].endLine
      }
      if t.kind == .punct, t.text == "}" || t.text == ";" {
        return last
      }
      last = t.endLine
      i += 1
    }
    return last
  }

  /// Reports whether the token at `i`, which starts a line, continues the
  /// statement before it: a dot, an operator, `where`, `->`, `throws` and
  /// the like.
  private func continuesStatement(_ i: Int) -> Bool {
    let t = tokens[i]
    if let p = self[safe: i - 1], p.kind == .punct, ["=", ",", ":", "&", "|"].contains(p.text) {
      return true
    }
    switch t.kind {
    case .punct: return !["}", ";"].contains(t.text)
    case .identifier: return ["where", "throws", "rethrows", "async", "in"].contains(t.text)
    default: return false
    }
  }
}
