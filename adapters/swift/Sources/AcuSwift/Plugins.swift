// The entry-point plugins: Vapor routes, ArgumentParser commands, and
// `@main` types with their own `main()`. Each reads tokens around the
// places that the index store names, and the index store resolves the
// names among those tokens.

import Foundation

/// The plugins that the Swift adapter knows, sorted.
let knownPlugins = ["argument-parser", "swift-main", "vapor"]

/// The USRs of ArgumentParser's command protocols.
private let commandProtocols: Set<String> = [
  "s:14ArgumentParser15ParsableCommandP", "s:14ArgumentParser20AsyncParsableCommandP",
]

/// The USR prefix of Vapor's `RoutesBuilder` and its extension's methods.
private let routesBuilder = "s:5Vapor13RoutesBuilderP"

/// The HTTP methods that Vapor's helpers name.
private let httpHelpers: [String: String] = [
  "get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "delete": "DELETE",
]

/// Holds one entry point before the adapter writes it.
struct Entry {
  /// The ID, before duplicates gain a suffix.
  var id: String
  /// The fields after the ID, in order.
  var fields: ObjectBuilder
  /// The file of the registration.
  var path: String
  /// The line of the registration.
  var line: Int
}

extension Extractor {
  /// Runs the plugins that the request names and returns their entry
  /// points, sorted by ID.
  func runPlugins() -> [JSON] {
    var entries: [Entry] = []
    for plugin in request.plugins {
      switch plugin.name {
      case "vapor": entries += vaporRoutes(options: plugin.options)
      case "argument-parser": entries += commands()
      case "swift-main": entries += mains()
      default: break
      }
    }
    var count: [String: Int] = [:]
    for e in entries { count[e.id, default: 0] += 1 }
    var out: [(String, JSON)] = []
    for e in entries {
      let id = count[e.id]! > 1 ? e.id + "@\(e.path):\(e.line)" : e.id
      out.append((id, .object([("id", .string(id))] + e.fields.pairs)))
    }
    var seen = Set<String>()
    return out.sorted { $0.0 < $1.0 }.filter { seen.insert($0.0).inserted }.map(\.1)
  }

  /// Returns the occurrences that start at a token of a file.
  func occurrences(at token: Token, in file: SourceFile) -> [IndexOccurrence] {
    file.occurrences.filter { $0.line == token.line && $0.column == token.column && !$0.has(Role.implicit) }
  }

  /// Returns the map's callable that a token names, if the index store
  /// resolves it.
  func callable(at index: Int, in file: SourceFile) -> Sym? {
    guard let token = file.tokens[safe: index] else { return nil }
    for occ in occurrences(at: token, in: file) {
      if let s = byUSR[canonical(occ.symbol.usr)], s.isCallable { return s }
    }
    return nil
  }

  /// Returns the range of tokens from a declaration's name to the end of
  /// its body, or to the end of its statement when it has none.
  func declarationTokens(_ sym: Sym) -> ClosedRange<Int>? {
    guard let n = sym.nameIndex else { return nil }
    let tf = sym.file.tokens
    var i = n
    while i < tf.tokens.count {
      let t = tf.tokens[i]
      if i > n && t.newlineBefore && t.kind == .identifier && declarationKeywords.contains(t.text) { return n...(i - 1) }
      if t.kind == .punct, t.text == "(" || t.text == "[", let close = tf.partner[i] {
        i = close + 1
        continue
      }
      if t.kind == .punct, t.text == "{", let close = tf.partner[i] { return n...close }
      if t.kind == .punct, t.text == "}" { return n...(i - 1) }
      i += 1
    }
    return n...(tf.tokens.count - 1)
  }

  /// Returns the string literals among the top-level arguments between a
  /// pair of parentheses, up to the first labelled argument.
  func stringArguments(_ tf: TokenFile, open: Int, close: Int) -> [String] {
    var out: [String] = []
    var i = open + 1
    while i < close {
      let t = tf.tokens[i]
      if t.kind == .identifier, let colon = tf[safe: i + 1], colon.kind == .punct, colon.text == ":",
        tf.tokens[i - 1].text == "(" || tf.tokens[i - 1].text == ","
      {
        break
      }
      if t.kind == .string, let v = t.value { out.append(v) }
      if t.kind == .punct, ["(", "[", "{"].contains(t.text), let c = tf.partner[i] {
        i = c + 1
        continue
      }
      i += 1
    }
    return out
  }

  /// Returns the token range of a labelled argument between a pair of
  /// parentheses, such as `use: show`.
  func labelledArgument(_ tf: TokenFile, open: Int, close: Int, label: String) -> ClosedRange<Int>? {
    var i = open + 1
    while i < close {
      let t = tf.tokens[i]
      if t.kind == .identifier, t.text == label, let colon = tf[safe: i + 1], colon.text == ":",
        tf.tokens[i - 1].text == "(" || tf.tokens[i - 1].text == ","
      {
        var j = i + 2
        while j < close, tf.tokens[j].text != "," {
          if tf.tokens[j].kind == .punct, ["(", "[", "{"].contains(tf.tokens[j].text), let c = tf.partner[j] {
            j = c + 1
            continue
          }
          j += 1
        }
        return j - 1 >= i + 2 ? (i + 2)...(j - 1) : nil
      }
      if t.kind == .punct, ["(", "[", "{"].contains(t.text), let c = tf.partner[i] {
        i = c + 1
        continue
      }
      i += 1
    }
    return nil
  }

  // MARK: Vapor

  /// Holds one call of a `RoutesBuilder` method.
  struct BuilderCall {
    /// The file.
    var file: SourceFile
    /// The index of the method's name token.
    var name: Int
    /// The method's name, without labels.
    var method: String
    /// The function that makes the call.
    var registrar: Sym
  }

  /// Finds Vapor's routes: `app.get("x", use: h)` and the other helpers,
  /// under the prefixes of `grouped`, `group` and collections.
  func vaporRoutes(options: JSON) -> [Entry] {
    var calls: [BuilderCall] = []
    for file in files.values.sorted(by: { $0.path < $1.path }) where !file.isTest {
      for occ in file.occurrences where occ.has(Role.call) && !occ.has(Role.implicit) && occ.symbol.usr.hasPrefix(routesBuilder) {
        guard let callerUSR = caller(of: occ), let registrar = byUSR[callerUSR], registrar.isCallable,
          let name = file.tokens.index(line: occ.line, column: occ.column)
        else { continue }
        calls.append(BuilderCall(file: file, name: name, method: baseName(occ.symbol.name), registrar: registrar))
      }
    }
    // A collection's boot(routes:) takes the prefixes of each builder that
    // registers it.
    var registrations: [String: [(BuilderCall, [String])]] = [:]
    for call in calls where call.method == "register" {
      let tf = call.file.tokens
      guard let open = tf[safe: call.name + 1], open.text == "(", let close = tf.partner[call.name + 1] else { continue }
      var boot: Sym?
      for i in (call.name + 2)..<close {
        for occ in occurrences(at: tf.tokens[i], in: call.file) {
          guard let s = byUSR[canonical(occ.symbol.usr)] else { continue }
          let type = s.kind == "constructor" ? s.parent : (s.isType ? s : nil)
          if let type, let b = symbols.first(where: { $0.parent === type && $0.name == "boot(routes:)" }) {
            boot = b
            break
          }
        }
        if boot != nil { break }
      }
      if let boot {
        registrations[boot.id, default: []].append((call, localPrefix(call.file, endingAt: call.name - 2, in: call.registrar)))
      }
    }
    var optionPrefixes: [String: [String]] = [:]
    for rule in options["prefixes"]?.array ?? [] {
      if let fn = rule["inFunc"]?.string, let prefix = rule["prefix"]?.string {
        optionPrefixes[fn, default: []].append(prefix)
      }
    }
    var memo: [String: [[String]]] = [:]
    /// Returns every prefix under which a function's routes answer.
    func bases(_ fn: Sym, depth: Int) -> [[String]] {
      if let m = memo[fn.id] { return m }
      var out: [[String]] = []
      for key in [fn.name, baseName(fn.name), fn.path.joined(separator: ".")] {
        for p in optionPrefixes[key] ?? [] { out.append(segments(p)) }
      }
      if depth < 8 {
        for (call, local) in registrations[fn.id] ?? [] {
          for b in bases(call.registrar, depth: depth + 1) { out.append(b + local) }
        }
      }
      if out.isEmpty { out = [[]] }
      memo[fn.id] = out
      return out
    }
    var entries: [Entry] = []
    for call in calls {
      let tf = call.file.tokens
      var method: String?
      var args: (Int, Int)?
      if let open = tf[safe: call.name + 1], open.text == "(", let close = tf.partner[call.name + 1] {
        args = (call.name + 1, close)
      }
      if let m = httpHelpers[call.method] {
        method = m
      } else if call.method == "on", let (open, _) = args, tf[safe: open + 1]?.text == ".", let m = tf[safe: open + 2] {
        method = m.text.uppercased()
      }
      guard let method else { continue }
      var path: [String] = []
      var handler = call.registrar
      var inline = false
      var external: String?
      if let (open, close) = args {
        path = stringArguments(tf, open: open, close: close).flatMap(segments)
        if let use = labelledArgument(tf, open: open, close: close, label: "use") {
          if let h = use.lazy.compactMap({ self.callable(at: $0, in: call.file) }).first {
            handler = h
          } else {
            external = tf.text(use.lowerBound, use.upperBound, source: call.file.lines)
          }
        } else if tf[safe: close + 1]?.text == "{" {
          inline = true
        }
      } else if tf[safe: call.name + 1]?.text == "{" {
        inline = true
      }
      let local = localPrefix(call.file, endingAt: call.name - 2, in: call.registrar)
      for base in bases(call.registrar, depth: 0) {
        let full = "/" + (base + local + path).joined(separator: "/")
        let name = method + " " + full
        var f = ObjectBuilder()
        f.set("kind", "http")
        f.set("name", name)
        f.set("method", method)
        f.set("path", full)
        f.set("handler", handler.id)
        f.flag("inline", inline)
        f.set("externalHandler", external)
        f.set("registrar", call.registrar.id)
        f.set("registeredAt", .object([("path", .string(call.file.path)), ("line", .int(tf.tokens[call.name].line))]))
        f.set("plugin", "vapor")
        entries.append(Entry(id: "http:" + name, fields: f, path: call.file.path, line: tf.tokens[call.name].line))
      }
    }
    return entries
  }

  /// Splits a path into its segments, without empty ones.
  func segments(_ path: String) -> [String] {
    path.split(separator: "/").map(String.init)
  }

  /// Returns the path prefix that the builder expression ending at token
  /// `end` adds inside the function `fn`: `grouped` adds its strings, a
  /// variable takes the prefix of its value, and a `group` closure's
  /// parameter takes the group's.
  func localPrefix(_ file: SourceFile, endingAt end: Int, in fn: Sym, depth: Int = 0) -> [String] {
    let tf = file.tokens
    guard depth < 16, let t = tf[safe: end], fn.file === file, let body = declarationTokens(fn) else { return [] }
    if t.kind == .punct, t.text == ")", let open = tf.partner[end], let callee = tf[safe: open - 1], callee.kind == .identifier,
      tf[safe: open - 2]?.text == "."
    {
      let base = localPrefix(file, endingAt: open - 3, in: fn, depth: depth + 1)
      return callee.text == "grouped" ? base + stringArguments(tf, open: open, close: end).flatMap(segments) : base
    }
    guard t.kind == .identifier else { return [] }
    // The nearest binding of the name before the use, inside the function.
    var i = end - 1
    while i > body.lowerBound {
      let b = tf.tokens[i]
      if b.kind == .identifier, b.text == t.text {
        if let kw = tf[safe: i - 1], kw.text == "let" || kw.text == "var", tf[safe: i + 1]?.text == "=" {
          return localPrefix(file, endingAt: statementEnd(tf, from: i + 2), in: fn, depth: depth + 1)
        }
        if tf[safe: i + 1]?.text == "in", let brace = tf[safe: i - 1], brace.text == "{",
          let close = tf[safe: i - 2], close.text == ")", let open = tf.partner[i - 2],
          tf[safe: open - 1]?.text == "group", tf[safe: open - 2]?.text == "."
        {
          return localPrefix(file, endingAt: open - 3, in: fn, depth: depth + 1)
            + stringArguments(tf, open: open, close: i - 2).flatMap(segments)
        }
      }
      i -= 1
    }
    return []
  }

  /// Returns the index of the last token of the expression that starts at `from`.
  func statementEnd(_ tf: TokenFile, from: Int) -> Int {
    var i = from
    var last = from
    while i < tf.tokens.count {
      let t = tf.tokens[i]
      if i > from && t.newlineBefore && t.text != "." { break }
      if t.kind == .punct, t.text == "}" || t.text == ";" { break }
      if t.kind == .punct, ["(", "[", "{"].contains(t.text), let close = tf.partner[i] {
        last = close
        i = close + 1
        continue
      }
      last = i
      i += 1
    }
    return last
  }

  // MARK: ArgumentParser

  /// Returns ArgumentParser's default name for a command type: its name in
  /// kebab case, as `ShelfCount` gives `shelf-count`.
  static func kebab(_ name: String) -> String {
    let chars = Array(name)
    var out = ""
    for (i, c) in chars.enumerated() {
      if c.isUppercase && i > 0 {
        let prev = chars[i - 1]
        let next = i + 1 < chars.count ? chars[i + 1] : nil
        if prev.isLowercase || prev.isNumber || (prev.isUppercase && next?.isLowercase == true) { out.append("-") }
      }
      out.append(contentsOf: c.lowercased())
    }
    return out
  }

  /// Finds ArgumentParser's commands: each root command of an executable
  /// target, and the subcommands that its configuration lists, joined by
  /// name.
  func commands() -> [Entry] {
    var isCommand = Set<String>()
    for file in files.values where !file.isTest {
      for occ in file.occurrences where !occ.has(Role.implicit) && commandProtocols.contains(occ.symbol.usr) {
        for base in occ.related(Role.baseOf) {
          let usr = base.kind == IndexKind.extension ? (extended[base.usr] ?? base.usr) : base.usr
          if let s = byUSR[usr] { isCommand.insert(s.id) }
        }
      }
    }
    var subcommands: [String: [(Sym, Int, SourceFile)]] = [:]
    var commandName: [String: (String, Int)] = [:]
    var listed = Set<String>()
    for id in isCommand.sorted() {
      let type = byID[id]!
      guard let config = symbols.first(where: { $0.parent === type && $0.name == "configuration" }),
        let range = declarationTokens(config)
      else { continue }
      let tf = config.file.tokens
      for i in range {
        let t = tf.tokens[i]
        guard t.kind == .identifier, tf[safe: i + 1]?.text == ":" else { continue }
        if t.text == "commandName", let v = tf[safe: i + 2], v.kind == .string, let value = v.value {
          commandName[id] = (value, v.line)
        }
        if t.text == "subcommands", tf[safe: i + 2]?.text == "[", let close = tf.partner[i + 2] {
          for j in (i + 3)..<close where tf.tokens[j].text == "self" && tf[safe: j - 1]?.text == "." {
            let nameToken = tf.tokens[j - 2]
            for occ in occurrences(at: nameToken, in: config.file) {
              if let s = byUSR[occ.symbol.usr], isCommand.contains(s.id),
                !(subcommands[id] ?? []).contains(where: { $0.0 === s })
              {
                subcommands[id, default: []].append((s, nameToken.line, config.file))
                listed.insert(s.id)
              }
            }
          }
        }
      }
    }
    var entries: [Entry] = []
    /// Adds the entry of one command, then its subcommands' entries.
    func walk(_ type: Sym, names: [String], at: (SourceFile, Int), seen: Set<String>) {
      let name = commandName[type.id]?.0 ?? Extractor.kebab(type.name)
      let chain = names + [name]
      if let run = symbols.first(where: { $0.parent === type && $0.name == "run()" }) {
        let full = chain.joined(separator: " ")
        var f = ObjectBuilder()
        f.set("kind", "cli")
        f.set("name", full)
        f.set("handler", run.id)
        f.set("registeredAt", .object([("path", .string(at.0.path)), ("line", .int(at.1))]))
        f.set("plugin", "argument-parser")
        entries.append(Entry(id: "cli:" + full, fields: f, path: at.0.path, line: at.1))
      }
      for (sub, line, file) in subcommands[type.id] ?? [] where !seen.contains(sub.id) {
        walk(sub, names: chain, at: (file, line), seen: seen.union([sub.id]))
      }
    }
    for id in isCommand.sorted() where !listed.contains(id) {
      let type = byID[id]!
      guard type.file.target.type == "executable" else { continue }
      walk(type, names: [], at: (type.file, type.line), seen: [id])
    }
    return entries
  }

  // MARK: @main

  /// Finds each `@main` type with its own `static func main()`: one `cli`
  /// entry, named after its module.
  func mains() -> [Entry] {
    var entries: [Entry] = []
    for type in symbols where type.isType && type.attributes.contains("@main") {
      guard let main = symbols.first(where: { $0.parent === type && $0.name == "main()" }) else { continue }
      var f = ObjectBuilder()
      f.set("kind", "cli")
      f.set("name", type.module)
      f.set("handler", main.id)
      f.set("registeredAt", .object([("path", .string(type.file.path)), ("line", .int(type.line))]))
      f.set("plugin", "swift-main")
      entries.append(Entry(id: "cli:" + type.module, fields: f, path: type.file.path, line: type.line))
    }
    return entries
  }
}
