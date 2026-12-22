// Builds the map of one Swift package: containers from the package's
// targets and folders, symbols from the symbol graphs, and edges, tests and
// entry points from the index store.

import Foundation

/// The limits of every run, written to the document's notes and to -help.
public let limits = [
  "The adapter compiles the package and its tests with swift build; a package that does not build with this toolchain on this system gives no map.",
  "Code that macros write stays out: the index store marks it implicit, and the adapter skips it. A macro's declaration still appears.",
  "A reference to a function inside another declaration counts as a call, even where the code passes the function on without calling it.",
  "A call through a protocol points at the protocol's requirement, and a call through a class at the class's method.",
  "Members that the compiler writes, such as memberwise initializers and members from protocol extensions, do not appear.",
  "An extension of a type from another module, the map's own modules included, appears as an item of its own.",
  "Code that #if leaves out for this system does not appear.",
]

/// The words that may stand before a declaration's keyword.
let modifierWords: Set<String> = [
  "public", "open", "internal", "fileprivate", "private", "package", "static", "class", "final", "override",
  "required", "convenience", "mutating", "nonmutating", "lazy", "weak", "unowned", "indirect", "nonisolated",
  "dynamic", "optional", "consuming", "borrowing", "distributed", "prefix", "postfix", "infix", "__consuming",
]

/// The keywords that open a declaration.
let declarationKeywords: Set<String> = [
  "func", "var", "let", "class", "struct", "enum", "case", "protocol", "actor", "extension", "init", "subscript",
  "typealias", "associatedtype", "macro", "deinit", "operator",
]

/// Builds the document for one request.
final class Extractor {
  /// The request.
  let request: Request
  /// The root, absolute, with symbolic links resolved.
  let root: String
  /// The repository root, absolute, with symbolic links resolved.
  let repoRoot: String
  /// The root's path relative to the repository root; empty when they agree.
  let rootRel: String
  /// The package, as SwiftPM describes it.
  var package = PackageInfo(name: "", targets: [])
  /// The files of the map and the test files, by absolute path.
  var files: [String: SourceFile] = [:]
  /// The map's symbols.
  var symbols: [Sym] = []
  /// The map's symbols by USR.
  var byUSR: [String: Sym] = [:]
  /// The map's symbols by ID, once the IDs hold their final form.
  var byID: [String: Sym] = [:]
  /// The containers, by ID.
  var containers: [String: ObjectBuilder] = [:]
  /// The outside modules that each unit imports.
  var externalImports: [String: Set<String>] = [:]
  /// The edges, by from, to and kind: the first line and the count.
  var edges: [String: (from: String, to: String, kind: String, line: Int, count: Int)] = [:]
  /// The tests that use each symbol, by the symbol's ID.
  var tests: [String: Set<TestUse>] = [:]
  /// The qualified names of outside symbols, by USR, from the symbol graphs.
  var outsideNames: [String: String] = [:]
  /// Each accessor's property, by USR.
  var accessorOf: [String: String] = [:]
  /// The declaration that holds each local symbol, by USR.
  var localOwner: [String: String] = [:]
  /// The type that each extension extends, by the extension's USR.
  var extended: [String: String] = [:]
  /// The USRs that the source defines, as opposed to the compiler.
  var defined: Set<String> = []
  /// Where each symbol's definition stands: file, line and the owning symbol.
  var definitions: [String: (file: SourceFile, line: Int, column: Int, owner: IndexSymbol?)] = [:]
  /// The map's paths, by module, for doc links: the path and the ID.
  var linkPaths: [String: [String: String]] = [:]
  /// The map's paths without argument labels, by module, for doc links.
  var linkBases: [String: [String: [String]]] = [:]
  /// The notes of this run, beyond the limits.
  var notes: [String] = []

  /// Prepares a run for a request.
  init(request: Request) {
    self.request = request
    repoRoot = Extractor.resolved(request.repoRoot)
    root = Extractor.resolved(request.root)
    if root == repoRoot {
      rootRel = ""
    } else if root.hasPrefix(repoRoot + "/") {
      rootRel = String(root.dropFirst(repoRoot.count + 1))
    } else {
      rootRel = ""
    }
  }

  /// Returns a path with symbolic links resolved.
  static func resolved(_ path: String) -> String {
    URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath().path
  }

  /// Returns a path relative to the root as a path relative to the repository root.
  func repoPath(_ rootRelative: String) -> String {
    if rootRelative.isEmpty || rootRelative == "." { return rootRel.isEmpty ? "." : rootRel }
    return rootRel.isEmpty ? rootRelative : rootRel + "/" + rootRelative
  }

  // MARK: Run

  /// Runs every step and returns the document.
  func run() throws -> JSON {
    for plugin in request.plugins where !knownPlugins.contains(plugin.name) {
      throw AdapterError(
        description: "unknown entry-point plugin \(plugin.name); the Swift adapter knows \(knownPlugins.joined(separator: ", "))")
    }
    let swift = request.options["swift"]?.string ?? "swift"
    package = try describePackage(swift: swift, root: root)
    let scratch = Extractor.absolute(request.options["scratchPath"]?.string ?? ".build/acu", base: root)
    readFiles()
    let graphsDir: String
    if request.options["skipBuild"]?.bool == true {
      graphsDir = scratch + "/symbolgraphs"
    } else {
      graphsDir = try buildPackage(swift: swift, root: root, scratch: scratch, modules: mapTargets)
    }
    let library = try request.options["indexStoreLibrary"]?.string ?? findIndexStoreLibrary(swift: swift)
    let store = try findIndexStore(scratch: scratch)
    var pathCache: [String: String] = [:]
    let occurrences = try readIndexStore(library: library, store: store) { path in
      if let hit = pathCache[path] { return files[hit] != nil }
      let r = Extractor.resolved(path)
      pathCache[path] = r
      return files[r] != nil
    }
    for (path, occs) in occurrences {
      files[pathCache[path] ?? Extractor.resolved(path)]?.occurrences += occs
    }
    indexFacts()
    let graphs = try readSymbolGraphs(in: URL(fileURLWithPath: graphsDir))
    buildContainers()
    buildSymbols(graphs)
    buildLinkPaths()
    let symbolJSON = symbolDocuments(graphs)
    buildIndexEdges()
    buildGraphEdges(graphs)
    findTests()
    let entryPoints = runPlugins()
    return document(symbols: symbolJSON, entryPoints: entryPoints)
  }

  /// Returns a path as absolute, relative to `base` when it is relative.
  static func absolute(_ path: String, base: String) -> String {
    path.hasPrefix("/") ? path : base + "/" + path
  }

  // MARK: Files and containers

  /// Reads the package's Swift files that the request allows.
  func readFiles() {
    for target in package.targets where target.isSwift && ["library", "executable", "test", "macro"].contains(target.type) {
      for source in target.sources where source.hasSuffix(".swift") {
        let rel = target.path.isEmpty ? source : target.path + "/" + source
        if !request.include.isEmpty && !matchesAny(rel, request.include) { continue }
        if matchesAny(rel, request.exclude) { continue }
        let isTest = target.type == "test" || matchesAny(rel, request.tests)
        let folder = (source as NSString).deletingLastPathComponent
        let unit = "swift:dir:" + target.module + (folder.isEmpty ? "" : "/" + folder)
        let abs = Extractor.resolved(root + "/" + rel)
        files[abs] = SourceFile(absolute: abs, path: repoPath(rel), target: target, isTest: isTest, unitID: unit)
      }
    }
  }

  /// The targets whose code the map shows, sorted by name.
  var mapTargets: [Target] {
    let used = Set(files.values.filter { !$0.isTest }.map(\.target.name))
    return package.targets.filter { used.contains($0.name) }
  }

  /// Makes the package, module, folder and file containers.
  func buildContainers() {
    let pkgID = "swift:pkg:" + package.name
    var pkg = ObjectBuilder()
    pkg.set("id", pkgID)
    pkg.set("kind", "package")
    pkg.set("languageKind", "package")
    pkg.set("name", package.name)
    pkg.set("path", repoPath(""))
    pkg.set("language", languageTag)
    containers[pkgID] = pkg
    for target in mapTargets {
      let id = "swift:mod:" + target.module
      var mod = ObjectBuilder()
      mod.set("id", id)
      mod.set("kind", "module")
      mod.set(
        "languageKind", target.type == "executable" ? "executable module" : target.type == "macro" ? "macro module" : "library module")
      mod.set("name", target.module)
      mod.set("path", repoPath(target.path))
      mod.set("parent", pkgID)
      mod.set("language", languageTag)
      containers[id] = mod
    }
    for file in files.values where !file.isTest {
      if containers[file.unitID] == nil {
        let folder = (file.path as NSString).deletingLastPathComponent
        var unit = ObjectBuilder()
        unit.set("id", file.unitID)
        unit.set("kind", "directory")
        unit.set("languageKind", "folder")
        unit.set("name", (folder as NSString).lastPathComponent)
        unit.set("path", folder.isEmpty ? "." : folder)
        unit.set("parent", "swift:mod:" + file.target.module)
        unit.set("language", languageTag)
        unit.set("unit", .bool(true))
        containers[file.unitID] = unit
      }
      var c = ObjectBuilder()
      c.set("id", file.containerID)
      c.set("kind", "file")
      c.set("languageKind", "file")
      c.set("name", (file.path as NSString).lastPathComponent)
      c.set("path", file.path)
      c.set("parent", file.unitID)
      c.set("language", languageTag)
      containers[file.containerID] = c
    }
  }

  // MARK: Index facts

  /// Reads the facts that later steps need from every occurrence: which
  /// symbols the source defines, accessors, extensions and local owners.
  func indexFacts() {
    for file in files.values.sorted(by: { $0.path < $1.path }) {
      for occ in file.occurrences {
        let usr = occ.symbol.usr
        if occ.has(Role.definition) && !occ.has(Role.implicit) {
          defined.insert(usr)
          if definitions[usr] == nil {
            let owner = occ.relations.first { $0.roles & Role.childOf != 0 }?.symbol
            definitions[usr] = (file, occ.line, occ.column, owner)
          }
          if occ.symbol.properties & IndexKind.local != 0 || occ.symbol.kind == 25 {
            if let owner = occ.related(Role.containedBy).first ?? occ.related(Role.childOf).first {
              localOwner[usr] = owner.usr
            }
          }
        }
        for rel in occ.relations {
          if rel.roles & Role.accessorOf != 0 { accessorOf[usr] = rel.symbol.usr }
          if rel.roles & Role.extendedBy != 0 { extended[rel.symbol.usr] = usr }
        }
      }
    }
  }

  /// Returns the declaration that an occurrence's USR stands for on the
  /// map: an accessor stands for its property, a local symbol for the
  /// declaration around it.
  func canonical(_ usr: String) -> String {
    var u = usr
    for _ in 0..<16 {
      if let p = accessorOf[u] {
        u = p
      } else if byUSR[u] == nil, let o = localOwner[u] {
        u = o
      } else {
        break
      }
    }
    return u
  }

  // MARK: Symbols

  /// Maps a symbol graph kind to the neutral kind and the Swift word.
  func kinds(of g: GraphSymbol, inType: Bool) -> (String, String)? {
    let keywords = Set((g.declarationFragments ?? []).filter { $0.kind == "keyword" }.map(\.spelling))
    switch g.kind.identifier {
    case "swift.struct": return ("struct", "struct")
    case "swift.class": return keywords.contains("actor") ? ("class", "actor") : ("class", "class")
    case "swift.enum": return ("enum", "enum")
    case "swift.enum.case": return ("constant", "case")
    case "swift.protocol": return ("interface", "protocol")
    case "swift.extension": return ("namespace", "extension")
    case "swift.func": return ("function", "function")
    case "swift.func.op": return inType ? ("method", "operator") : ("function", "operator")
    case "swift.method", "swift.type.method": return ("method", "method")
    case "swift.init": return ("constructor", "initializer")
    case "swift.deinit": return ("method", "deinitializer")
    case "swift.subscript", "swift.type.subscript": return ("method", "subscript")
    case "swift.property", "swift.type.property": return ("property", "property")
    case "swift.var": return keywords.contains("let") ? ("constant", "constant") : ("variable", "variable")
    case "swift.typealias": return ("type_alias", "typealias")
    case "swift.associatedtype": return ("type_alias", "associated type")
    case "swift.macro": return ("macro", "macro")
    default: return nil
    }
  }

  /// Returns the file of a symbol graph location, when the map holds it.
  func file(of location: GraphSymbol.Location?) -> SourceFile? {
    guard let uri = location?.uri, let url = URL(string: uri) else { return nil }
    return files[Extractor.resolved(url.path)]
  }

  /// Makes the map's symbols from the symbol graphs, and the deinitializers
  /// from the index store.
  func buildSymbols(_ graphs: [SymbolGraph]) {
    let modules = Set(mapTargets.map(\.module))
    var graphByUSR: [String: (GraphSymbol, String)] = [:]
    var memberOf: [String: String] = [:]
    for graph in graphs {
      for rel in graph.relationships {
        if let name = rel.targetFallback { outsideNames[rel.target] = name }
      }
      guard modules.contains(graph.module.name) else { continue }
      for s in graph.symbols where graphByUSR[s.identifier.precise] == nil {
        graphByUSR[s.identifier.precise] = (s, graph.module.name)
      }
      for rel in graph.relationships where ["memberOf", "requirementOf", "optionalRequirementOf"].contains(rel.kind) {
        if memberOf[rel.source] == nil { memberOf[rel.source] = rel.target }
      }
      for rel in graph.relationships where rel.kind == "extensionTo" {
        extended[rel.source] = rel.target
      }
    }
    for usr in graphByUSR.keys.sorted() {
      let (g, module) = graphByUSR[usr]!
      guard let file = file(of: g.location), !file.isTest, file.target.module == module else { continue }
      guard !usr.contains("::SYNTHESIZED::"), !(g.pathComponents.last ?? "").hasPrefix("$") else { continue }
      // A block for an extension of a type of the same module adds nothing:
      // its members join the type.
      if g.kind.identifier == "swift.extension", let target = extended[usr], graphByUSR[target]?.1 == module { continue }
      guard defined.contains(usr) || g.kind.identifier == "swift.extension" else { continue }
      let owner = memberOf[usr].flatMap { graphByUSR[$0] }
      guard let (kind, lkind) = kinds(of: g, inType: owner != nil) else { continue }
      var path = g.pathComponents
      if g.kind.identifier == "swift.extension" || owner?.0.kind.identifier == "swift.extension" {
        path = g.pathComponents
      }
      let pos = g.location!.position
      let sym = Sym(
        usr: usr, kind: kind, languageKind: lkind, name: path.last ?? "", module: module, path: path, file: file,
        line: pos.line + 1, column: pos.character + 1, exported: g.accessLevel == "public" || g.accessLevel == "open",
        graph: g, access: g.accessLevel)
      symbols.append(sym)
      byUSR[usr] = sym
    }
    for sym in symbols {
      if let owner = memberOf[sym.usr], let parent = byUSR[owner] {
        sym.parent = parent
      }
    }
    // The symbol graph leaves deinitializers out; the index store has them.
    for (usr, def) in definitions.sorted(by: { $0.key < $1.key }) where byUSR[usr] == nil && !def.file.isTest {
      guard let owner = def.owner, let parent = byUSR[owner.usr], parent.module == def.file.target.module else { continue }
      guard fileOccurrenceKind(usr, in: def.file) == IndexKind.destructor else { continue }
      let sym = Sym(
        usr: usr, kind: "method", languageKind: "deinitializer", name: "deinit", module: parent.module,
        path: parent.path + ["deinit"], file: def.file, line: def.line, column: def.column, exported: false, graph: nil,
        access: "internal")
      sym.parent = parent
      symbols.append(sym)
      byUSR[usr] = sym
    }
    // Two symbols with one ID gain the place of their declaration.
    var seen: [String: [Sym]] = [:]
    for sym in symbols { seen[sym.id, default: []].append(sym) }
    for (_, same) in seen where same.count > 1 {
      for sym in same { sym.id += "@\(sym.file.path):\(sym.line)" }
    }
    symbols.sort { $0.id < $1.id }
    for sym in symbols { byID[sym.id] = sym }
  }

  /// Returns the index store's kind of a symbol that a file defines.
  func fileOccurrenceKind(_ usr: String, in file: SourceFile) -> Int32? {
    file.occurrences.first { $0.symbol.usr == usr }?.symbol.kind
  }

  /// Records each symbol's path for the resolution of doc links.
  func buildLinkPaths() {
    for sym in symbols {
      let key = sym.path.joined(separator: "/")
      if linkPaths[sym.module, default: [:]][key] == nil { linkPaths[sym.module, default: [:]][key] = sym.id }
      let base = sym.path.map(baseName).joined(separator: "/")
      linkBases[sym.module, default: [:]][base, default: []].append(sym.id)
    }
  }

  /// Returns a name without its argument labels: `borrow` for `borrow(_:for:)`.
  func baseName(_ name: String) -> String {
    guard let paren = name.firstIndex(of: "("), paren != name.startIndex else { return name }
    return String(name[..<paren])
  }

  /// Resolves a DocC link from a doc in `module`, written at `context`.
  func resolveLink(_ target: String, module: String, context: [String]) -> String? {
    var text = target
    if text.hasPrefix("doc:") { text = String(text.dropFirst(4)) }
    if text.hasPrefix("/") { text = String(text.dropFirst()) }
    let parts = text.split(separator: "/").map { stripDisambiguation(String($0)) }
    guard !parts.isEmpty else { return nil }
    let modules = Set(mapTargets.map(\.module))
    /// Looks a path up in one module, with labels, then without.
    func lookup(_ m: String, _ p: [String]) -> String? {
      if p.isEmpty { return modules.contains(m) ? "swift:mod:" + m : nil }
      if let id = linkPaths[m]?[p.joined(separator: "/")] { return id }
      if let ids = linkBases[m]?[p.map(baseName).joined(separator: "/")], ids.count == 1 { return ids[0] }
      return nil
    }
    if modules.contains(parts[0]), let id = lookup(parts[0], Array(parts.dropFirst())) { return id }
    for k in stride(from: context.count, through: 0, by: -1) {
      if let id = lookup(module, Array(context.prefix(k)) + parts) { return id }
    }
    for m in modules.sorted() where m != module {
      if let id = lookup(m, parts) { return id }
    }
    return nil
  }

  // MARK: Symbol documents

  /// Returns the declaration head before a symbol's name: its attributes as
  /// written, and its modifiers.
  func head(of sym: Sym) -> (attributes: [String], modifiers: [String], name: Int?) {
    let tf = sym.file.tokens
    var n = tf.index(line: sym.line, column: sym.column)
    if n == nil, let start = tf.firstIndex(onOrAfter: sym.line) {
      let base = baseName(sym.name)
      var i = start
      while i < tf.tokens.count, tf.tokens[i].line == sym.line {
        if tf.tokens[i].text == base || (sym.languageKind == "extension" && tf.tokens[i].text == "extension") {
          n = i
          break
        }
        i += 1
      }
    }
    guard let name = n else { return ([], [], nil) }
    var attributes: [String] = []
    var modifiers: [String] = []
    var i = name - 1
    if !["init", "subscript", "deinit", "extension"].contains(tf.tokens[name].text),
      let t = tf[safe: i], t.kind == .identifier, declarationKeywords.contains(t.text)
    {
      i -= 1
    }
    while let t = tf[safe: i] {
      if t.kind == .identifier && modifierWords.contains(t.text) {
        modifiers.append(t.text)
        i -= 1
      } else if t.kind == .attribute {
        attributes.append(t.text)
        i -= 1
      } else if t.kind == .punct, t.text == ")", let open = tf.partner[i], let before = tf[safe: open - 1] {
        let inner = tf.text(open, i, source: sym.file.lines)
        if before.kind == .attribute {
          attributes.append(before.text + inner)
        } else if before.kind == .identifier && modifierWords.contains(before.text) {
          modifiers.append(before.text + inner)
        } else {
          break
        }
        i = open - 2
      } else {
        break
      }
    }
    return (attributes.reversed(), modifiers.reversed(), name)
  }

  /// Joins the spellings of fragments.
  func spell(_ fragments: ArraySlice<Fragment>) -> String {
    fragments.map(\.spelling).joined()
  }

  /// Returns the IDs of the map's symbols that fragments name, in order,
  /// once each.
  func refs(_ fragments: ArraySlice<Fragment>) -> [String] {
    var out: [String] = []
    for f in fragments {
      if let usr = f.preciseIdentifier, let s = byUSR[usr], !out.contains(s.id) { out.append(s.id) }
    }
    return out
  }

  /// Returns the type text of a property, a variable or an alias, and the
  /// IDs that it names.
  func declaredType(_ sym: Sym) -> (String, [String])? {
    guard let frags = sym.graph?.declarationFragments,
      let nameAt = frags.firstIndex(where: { $0.kind == "identifier" })
    else { return nil }
    let marker = sym.kind == "type_alias" && sym.languageKind == "typealias" ? "=" : ":"
    guard sym.languageKind != "case",
      let sep = frags[(nameAt + 1)...].firstIndex(where: { $0.kind == "text" && $0.spelling.contains(marker) })
    else { return nil }
    var parts = Array(frags[sep...])
    if let first = parts.first, let range = first.spelling.range(of: marker) {
      parts[0].spelling = String(first.spelling[range.upperBound...])
    }
    if let brace = parts.firstIndex(where: { $0.kind == "text" && $0.spelling.contains("{") }) {
      parts[brace].spelling = String(parts[brace].spelling[..<parts[brace].spelling.firstIndex(of: "{")!])
      parts = Array(parts[...brace])
    }
    let text = spell(parts[...]).trimmingCharacters(in: .whitespaces)
    guard !text.isEmpty else { return nil }
    return (text, refs(parts[...]))
  }

  /// Returns the generic parameters that a declaration writes after its
  /// name, such as `<T>`.
  func typeParams(_ sym: Sym) -> String? {
    guard let frags = sym.graph?.declarationFragments,
      let nameAt = frags.firstIndex(where: { $0.kind == "identifier" }),
      nameAt + 1 < frags.count, frags[nameAt + 1].spelling.hasPrefix("<")
    else { return nil }
    var out = ""
    var depth = 0
    for f in frags[(nameAt + 1)...] {
      for c in f.spelling {
        if depth == 0 && !out.isEmpty { return out }
        if c == "<" { depth += 1 }
        if c == ">" { depth -= 1 }
        out.append(c)
      }
    }
    return out.isEmpty ? nil : out
  }

  /// Returns a callable's signature and the IDs that its parameters and
  /// result name.
  func signature(_ sym: Sym) -> (JSON, params: [String], results: [String])? {
    guard let g = sym.graph, sym.isCallable || sym.kind == "macro" else { return nil }
    var params: [JSON] = []
    var paramRefs: [String] = []
    for p in g.functionSignature?.parameters ?? [] {
      let frags = p.declarationFragments ?? []
      var typeStart = 0
      if let sep = frags.firstIndex(where: { $0.kind == "text" && $0.spelling.contains(":") }) {
        typeStart = sep
      }
      var parts = Array(frags[typeStart...])
      if let first = parts.first, first.kind == "text", let colon = first.spelling.firstIndex(of: ":") {
        parts[0].spelling = String(first.spelling[first.spelling.index(after: colon)...])
      }
      var type = spell(parts[...]).trimmingCharacters(in: .whitespaces)
      let r = refs(parts[...])
      paramRefs += r
      var param = ObjectBuilder()
      param.set("name", frags.first { $0.kind == "internalParam" }?.spelling ?? p.name)
      var rest = false
      if type.hasSuffix("...") {
        rest = true
        type = String(type.dropLast(3))
      }
      param.set("type", type)
      param.set("refs", strings: r)
      param.flag("rest", rest)
      params.append(param.json)
    }
    var results: [JSON] = []
    var resultRefs: [String] = []
    if sym.kind != "constructor", let returns = g.functionSignature?.returns {
      let text = spell(returns[...]).trimmingCharacters(in: .whitespaces)
      if !text.isEmpty && text != "()" && text != "Void" {
        resultRefs = refs(returns[...])
        var result = ObjectBuilder()
        result.set("type", text)
        result.set("refs", strings: resultRefs)
        results.append(result.json)
      }
    }
    var sig = ObjectBuilder()
    sig.set("typeParams", typeParams(sym))
    sig.set("params", .array(params))
    sig.set("results", .array(results))
    sig.set("text", spell((g.declarationFragments ?? [])[...]))
    return (sig.json, paramRefs, resultRefs)
  }

  /// Returns the value that a constant or an enum case writes after `=`,
  /// on the declaration's own line.
  func value(_ sym: Sym, nameIndex: Int?) -> String? {
    guard sym.kind == "constant", let n = nameIndex else { return nil }
    let tf = sym.file.tokens
    var i = n + 1
    while let t = tf[safe: i], t.line == tf.tokens[n].line, !(t.kind == .punct && t.text == "=") { i += 1 }
    guard let eq = tf[safe: i], eq.kind == .punct, eq.text == "=" else { return nil }
    var j = i + 1
    var last = i
    while let t = tf[safe: j], !(t.newlineBefore && j > i + 1), !(t.kind == .punct && (t.text == "," || t.text == ";" || t.text == "}")) {
      if t.kind == .punct, ["(", "[", "{"].contains(t.text), let close = tf.partner[j] {
        j = close + 1
        last = close
        continue
      }
      last = j
      j += 1
    }
    guard last > i else { return nil }
    let text = tf.text(i + 1, last, source: sym.file.lines)
    return text.count > 80 ? String(text.prefix(79)) + "…" : text
  }

  /// Returns the `///` or `/** */` doc right above a line of a file, for a
  /// symbol that the symbol graph leaves out.
  func docAbove(_ file: SourceFile, line: Int) -> String? {
    var i = line - 2
    var found: [String] = []
    while i >= 0 {
      let t = file.lines[i].trimmingCharacters(in: .whitespaces)
      if t.hasPrefix("///") {
        found.insert(String(t.dropFirst(3).drop { $0 == " " }), at: 0)
        i -= 1
      } else if t.hasPrefix("@") && found.isEmpty {
        i -= 1
      } else {
        break
      }
    }
    return found.isEmpty ? nil : found.joined(separator: "\n")
  }

  /// Returns the comment at the top of a file, unless it holds a licence.
  func fileDoc(_ file: SourceFile) -> String? {
    var found: [String] = []
    for line in file.lines {
      let t = line.trimmingCharacters(in: .whitespaces)
      if t.hasPrefix("//") && !t.hasPrefix("///") {
        found.append(String(t.dropFirst(2).drop { $0 == " " }))
      } else if t.isEmpty && found.isEmpty {
        continue
      } else {
        break
      }
    }
    let text = found.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
    let lower = text.lowercased()
    if text.isEmpty || lower.contains("copyright") || lower.contains("license") || text.hasPrefix("swift-tools-version") {
      return nil
    }
    return text
  }

  /// Returns the deprecation message of a symbol, or nil when it counts as
  /// current.
  func deprecation(_ sym: Sym) -> String? {
    for a in sym.graph?.availability ?? [] where a.isUnconditionallyDeprecated == true || a.deprecated != nil {
      return a.message ?? ""
    }
    return nil
  }

  /// Writes each symbol as JSON, and records its type edges and doc links.
  func symbolDocuments(_ graphs: [SymbolGraph]) -> [JSON] {
    var out: [JSON] = []
    for sym in symbols {
      let (attributes, modifiers, nameIndex) = head(of: sym)
      sym.attributes = attributes
      sym.nameIndex = nameIndex
      let tf = sym.file.tokens
      var endLine = sym.line
      if let n = nameIndex { endLine = max(sym.line, tf.declarationEnd(from: n)) }
      var o = ObjectBuilder()
      o.set("id", sym.id)
      o.set("kind", sym.kind)
      o.set("languageKind", sym.languageKind)
      o.set("name", sym.name)
      o.set("parent", sym.parent?.id ?? sym.file.containerID)
      o.set("language", languageTag)
      o.set("exported", .bool(sym.exported))
      var loc = ObjectBuilder()
      loc.set("path", sym.file.path)
      loc.set("line", .int(sym.line))
      loc.set("endLine", .int(endLine))
      o.set("location", loc.json)
      let raw =
        sym.graph?.docComment.map { $0.lines.map(\.text).joined(separator: "\n") }
        ?? (sym.graph == nil ? docAbove(sym.file, line: sym.line) : nil)
      let deprecated = deprecation(sym)
      if raw != nil || deprecated != nil {
        let context = sym.isType ? sym.path : Array(sym.path.dropLast())
        o.set(
          "doc",
          normalizeDoc(raw ?? "", deprecated: deprecated) { [self] in
            resolveLink($0, module: sym.module, context: context)
          })
      }
      if sym.isType, let tp = typeParams(sym) { o.set("typeParams", tp) }
      if let (sig, params, results) = signature(sym) {
        o.set("signature", sig)
        for r in params { addTypeEdge(sym, r, "param_type") }
        for r in results { addTypeEdge(sym, r, "return_type") }
      }
      if ["property", "variable", "constant", "type_alias"].contains(sym.kind), let (text, r) = declaredType(sym) {
        var t = ObjectBuilder()
        t.set("text", text)
        t.set("refs", strings: r)
        o.set("type", t.json)
        if sym.kind != "type_alias" {
          for id in r { addTypeEdge(sym, id, "field_type") }
        }
      }
      o.set("value", value(sym, nameIndex: nameIndex))
      var mods = Set(modifiers)
      mods.insert(sym.access)
      for f in sym.graph?.declarationFragments ?? [] where f.kind == "keyword" && ["async", "throws", "rethrows"].contains(f.spelling) {
        mods.insert(f.spelling)
      }
      if sym.kind == "namespace" { mods.remove(sym.access) }
      o.set("modifiers", strings: mods.sorted())
      o.set("annotations", strings: Set(attributes).sorted())
      out.append(o.json)
    }
    return out
  }

  // MARK: Edges

  /// Records one edge, or counts one more use of it.
  func addEdge(_ from: String, _ to: String, _ kind: String, line: Int) {
    let key = from + "\u{0}" + to + "\u{0}" + kind
    if let old = edges[key] {
      edges[key] = (from, to, kind, min(old.line, line), old.count + 1)
    } else {
      edges[key] = (from, to, kind, line, 1)
    }
  }

  /// Records a type edge from a declaration to a type that it names.
  func addTypeEdge(_ sym: Sym, _ to: String, _ kind: String) {
    guard let target = byID[to], target.isType, target.id != sym.id else { return }
    let key = sym.id + "\u{0}" + to + "\u{0}" + kind
    if edges[key] == nil { edges[key] = (sym.id, to, kind, sym.line, 1) }
  }

  /// Returns the map's symbol that an occurrence's caller names: the
  /// `calledBy` relation, else the `containedBy` one.
  func caller(of occ: IndexOccurrence) -> String? {
    let rel = occ.related(Role.calledBy).first ?? occ.related(Role.containedBy).first
    return rel.map { canonical($0.usr) }
  }

  /// Records calls, base types, outside bases and imports from the index store.
  func buildIndexEdges() {
    for file in files.values.sorted(by: { $0.path < $1.path }) where !file.isTest {
      for occ in file.occurrences where !occ.has(Role.implicit) {
        let target = byUSR[canonical(occ.symbol.usr)]
        if occ.symbol.kind == IndexKind.module && occ.has(Role.reference) {
          let name = occ.symbol.name
          if !package.targets.contains(where: { $0.module == name }) && name != "Swift" && !name.hasPrefix("_") {
            externalImports[file.unitID, default: []].insert(name)
          }
          continue
        }
        if occ.roles & Role.baseOf != 0 || occ.relations.contains(where: { $0.roles & Role.baseOf != 0 }) {
          for base in occ.related(Role.baseOf) {
            var fromUSR = base.usr
            if base.kind == IndexKind.extension {
              fromUSR = byUSR[base.usr] != nil ? base.usr : (extended[base.usr] ?? base.usr)
            }
            guard let from = byUSR[fromUSR] else { continue }
            if let to = target {
              if to.kind == "interface" {
                addEdge(from.id, to.id, from.kind == "interface" ? "extends" : "implements", line: occ.line)
              } else if to.kind == "class" && from.kind == "class" {
                addEdge(from.id, to.id, "extends", line: occ.line)
              }
            } else if occ.symbol.kind == IndexKind.protocol || occ.symbol.kind == IndexKind.class {
              from.satisfies.insert(outsideNames[occ.symbol.usr] ?? occ.symbol.name)
            }
          }
          continue
        }
        guard occ.has(Role.reference), let to = target else { continue }
        if let callerUSR = caller(of: occ), let from = byUSR[callerUSR] {
          if to.isCallable && (from.isCallable || from.kind == "property") && to.id != from.id {
            addEdge(from.id, to.id, "calls", line: occ.line)
          }
        }
        if to.file.unitID != file.unitID {
          addEdge(file.unitID, to.file.unitID, "imports", line: occ.line)
        }
      }
    }
  }

  /// Records the overrides that the symbol graphs name.
  func buildGraphEdges(_ graphs: [SymbolGraph]) {
    for graph in graphs {
      for rel in graph.relationships where rel.kind == "overrides" {
        guard let from = byUSR[rel.source], let to = byUSR[rel.target], to.parent?.kind == "class" else { continue }
        addEdge(from.id, to.id, "overrides", line: from.line)
      }
    }
  }

  // MARK: Tests

  /// Holds one test's use of a symbol.
  struct TestUse: Hashable {
    /// The test's name, as `swift test --list-tests` prints it.
    var name: String
    /// The test file's path.
    var path: String
    /// The test's line.
    var line: Int
  }

  /// Finds the XCTest and Swift Testing tests, and records the symbols that
  /// each one uses.
  func findTests() {
    var found: [String: TestUse] = [:]
    for file in files.values.sorted(by: { $0.path < $1.path }) where file.isTest {
      for occ in file.occurrences where !occ.has(Role.implicit) {
        let isXCTest =
          occ.has(Role.definition) && occ.symbol.kind == IndexKind.instanceMethod
          && occ.symbol.properties & IndexKind.unitTest != 0 && occ.symbol.name.hasSuffix("()")
        let isSwiftTesting = occ.symbol.kind == IndexKind.macro && occ.symbol.usr.hasPrefix("s:7Testing4Test")
        if isXCTest {
          found[occ.symbol.usr] = testUse(occ.symbol.usr, name: occ.symbol.name, file: file, xctest: true)
        } else if isSwiftTesting, let fn = occ.related(Role.containedBy).first {
          found[fn.usr] = testUse(fn.usr, name: fn.name, file: file, xctest: false)
        }
      }
    }
    for file in files.values where file.isTest {
      for occ in file.occurrences where !occ.has(Role.implicit) && occ.has(Role.reference) {
        guard let callerUSR = caller(of: occ), let test = found[callerUSR], let to = byUSR[canonical(occ.symbol.usr)] else { continue }
        tests[to.id, default: []].insert(test)
      }
    }
  }

  /// Returns a test's name and place.
  func testUse(_ usr: String, name: String, file: SourceFile, xctest: Bool) -> TestUse {
    let def = definitions[usr]
    let module = file.target.module
    var label = xctest ? baseName(name) : name
    if let owner = def?.owner, IndexKind.isType(owner.kind) {
      label = module + "." + owner.name + "/" + label
    } else {
      label = module + "/" + label
    }
    return TestUse(name: label, path: def?.file.path ?? file.path, line: def?.line ?? 1)
  }

  // MARK: Document

  /// Reads the root article of a module's DocC catalogue, if any.
  func moduleDoc(_ target: Target) -> String? {
    let folder = root + "/" + target.path
    guard let names = try? FileManager.default.contentsOfDirectory(atPath: folder) else { return nil }
    for name in names.sorted() where name.hasSuffix(".docc") {
      let docc = folder + "/" + name
      for article in ((try? FileManager.default.contentsOfDirectory(atPath: docc)) ?? []).sorted() where article.hasSuffix(".md") {
        guard let text = try? String(contentsOfFile: docc + "/" + article, encoding: .utf8) else { continue }
        var lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        guard let first = lines.first, first.trimmingCharacters(in: .whitespaces) == "# ``\(target.module)``" else { continue }
        lines.removeFirst()
        return lines.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
      }
    }
    return nil
  }

  /// Assembles the sorted document.
  func document(symbols symbolJSON: [JSON], entryPoints: [JSON]) -> JSON {
    for target in mapTargets {
      if let doc = moduleDoc(target) {
        containers["swift:mod:" + target.module]?.set(
          "doc",
          normalizeDoc(doc, deprecated: nil) { [self] in
            resolveLink($0, module: target.module, context: [])
          })
      }
    }
    for file in files.values where !file.isTest {
      if let doc = fileDoc(file) {
        containers[file.containerID]?.set(
          "doc",
          normalizeDoc(doc, deprecated: nil) { [self] in
            resolveLink($0, module: file.target.module, context: [])
          })
      }
    }
    for (unit, names) in externalImports {
      containers[unit]?.set("externalImports", strings: names.sorted())
    }
    var edgeList = Array(edges.values)
    edgeList.sort { ($0.from, $0.kind, $0.line, $0.to) < ($1.from, $1.kind, $1.line, $1.to) }
    let edgeJSON: [JSON] = edgeList.map { e in
      var o = ObjectBuilder()
      o.set("from", e.from)
      o.set("to", e.to)
      o.set("kind", e.kind)
      o.set("confidence", "exact")
      o.set("line", .int(e.line))
      if e.count > 1 { o.set("count", .int(e.count)) }
      return o.json
    }
    var symbolsOut = symbolJSON
    for (i, sym) in symbols.enumerated() where !sym.satisfies.isEmpty {
      if case var .object(pairs) = symbolsOut[i] {
        pairs.append(("satisfies", .array(sym.satisfies.sorted().map(JSON.string))))
        symbolsOut[i] = .object(pairs)
      }
    }
    var run = ObjectBuilder()
    run.set("name", "swift")
    run.set("version", adapterVersion)
    run.set("language", languageTag)
    run.set("root", repoPath(""))
    run.set("notes", strings: limits + notes)
    var meta = ObjectBuilder()
    meta.set("schemaVersion", .int(1))
    meta.set("tool", .object([("name", .string(adapterName)), ("version", .string(adapterVersion))]))
    meta.set("generated", "")
    meta.set("languages", .array([.string(languageTag)]))
    meta.set("adapters", .array([run.json]))
    var doc = ObjectBuilder()
    doc.set("version", .int(1))
    doc.set("meta", meta.json)
    doc.set("containers", .array(containers.keys.sorted().map { containers[$0]!.json }))
    doc.set("symbols", .array(symbolsOut))
    doc.set("edges", .array(edgeJSON))
    doc.set("entryPoints", array: entryPoints)
    if !tests.isEmpty {
      doc.set(
        "tests",
        .object(
          tests.keys.sorted().map { key in
            let uses = tests[key]!.sorted { ($0.path, $0.line, $0.name) < ($1.path, $1.line, $1.name) }
            return (
              key,
              .array(
                uses.map { u in
                  .object([("name", .string(u.name)), ("location", .object([("path", .string(u.path)), ("line", .int(u.line))]))])
                })
            )
          }))
    }
    return doc.json
  }
}
