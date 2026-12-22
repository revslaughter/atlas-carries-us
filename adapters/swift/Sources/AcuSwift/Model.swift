// The adapter's view of the project while it builds the map: the request,
// the files, and the symbols with what the compiler said about each.

import Foundation

/// The program's name, at the start of each message.
public let adapterName = "acu-adapter-swift"

/// The adapter's version, written to the document's meta.
public let adapterVersion = "0.1.0"

/// The language tag of every ID and of the document's meta.
let languageTag = "swift"

/// Holds one entry-point plugin that the request asks for.
struct PluginRequest {
  /// The plugin's name.
  var name: String
  /// The plugin's options.
  var options: JSON
}

/// Holds a protocol-1 request, read and checked.
struct Request {
  /// The folder to read, as given.
  var root: String
  /// The repository root, as given.
  var repoRoot: String
  /// Globs of files to read, relative to the root.
  var include: [String]
  /// Globs of files to leave out, relative to the root.
  var exclude: [String]
  /// Globs of more test files, relative to the root.
  var tests: [String]
  /// The adapter's options.
  var options: JSON
  /// The plugins to run.
  var plugins: [PluginRequest]

  /// Reads a request from its JSON.
  init(json: JSON) throws {
    guard json["protocol"]?.int == 1 else {
      throw AdapterError(
        description: "the request speaks protocol \(json["protocol"].map { "\($0)" } ?? "none"); this adapter speaks protocol 1 only")
    }
    guard let root = json["root"]?.string else {
      throw AdapterError(description: "the request names no root; give the folder to read in root")
    }
    self.root = root
    repoRoot = json["repoRoot"]?.string ?? root
    include = (json["include"]?.array ?? []).compactMap(\.string)
    exclude = (json["exclude"]?.array ?? []).compactMap(\.string)
    tests = (json["tests"]?.array ?? []).compactMap(\.string)
    options = json["options"] ?? .object([])
    plugins = (json["entryPoints"]?.array ?? []).compactMap { e in
      e["plugin"]?.string.map { PluginRequest(name: $0, options: e["options"] ?? .object([])) }
    }
  }
}

/// Holds one source file of the package.
final class SourceFile {
  /// The absolute path, with symbolic links resolved.
  let absolute: String
  /// The path relative to the repository root.
  let path: String
  /// The target that compiles it.
  let target: Target
  /// True for a file of a test target, or one that a test glob matches.
  let isTest: Bool
  /// The ID of the unit that holds it.
  let unitID: String
  /// The source text, split into lines.
  let lines: [Substring]
  /// The tokens.
  let tokens: TokenFile
  /// The index store's occurrences in the file.
  var occurrences: [IndexOccurrence] = []

  /// Reads a file's text and tokens.
  init(absolute: String, path: String, target: Target, isTest: Bool, unitID: String) {
    self.absolute = absolute
    self.path = path
    self.target = target
    self.isTest = isTest
    self.unitID = unitID
    let text = (try? String(contentsOfFile: absolute, encoding: .utf8)) ?? ""
    lines = text.split(separator: "\n", omittingEmptySubsequences: false)
    tokens = TokenFile(text)
  }

  /// Returns the ID of the file's container.
  var containerID: String { "swift:file:" + path }
}

/// Holds one symbol of the map while the adapter builds it.
final class Sym {
  /// The symbol's USR.
  let usr: String
  /// The ID, before duplicates gain a suffix.
  var id: String
  /// The neutral kind.
  let kind: String
  /// The Swift word.
  let languageKind: String
  /// The declared name, with argument labels.
  let name: String
  /// The module that declares it.
  let module: String
  /// The path from the module, as DocC writes it.
  let path: [String]
  /// The file that declares it.
  let file: SourceFile
  /// The line of the declared name.
  let line: Int
  /// The column of the declared name, counted from 1.
  let column: Int
  /// The owning symbol, for a member.
  var parent: Sym?
  /// True when code outside the module may use it.
  let exported: Bool
  /// The symbol graph's record, when the symbol came from one.
  let graph: GraphSymbol?
  /// The access level.
  let access: String
  /// The outside protocols and classes that the code names as bases.
  var satisfies: Set<String> = []
  /// The attributes before the declaration, as written.
  var attributes: [String] = []
  /// The index of the declared name's token in the file.
  var nameIndex: Int?

  /// Makes a symbol.
  init(
    usr: String, kind: String, languageKind: String, name: String, module: String, path: [String], file: SourceFile,
    line: Int, column: Int, exported: Bool, graph: GraphSymbol?, access: String
  ) {
    self.usr = usr
    self.kind = kind
    self.languageKind = languageKind
    self.name = name
    self.module = module
    self.path = path
    self.file = file
    self.line = line
    self.column = column
    self.exported = exported
    self.graph = graph
    self.access = access
    id = "swift:" + module + "#" + path.joined(separator: ".")
  }

  /// Reports whether the symbol runs code: calls inside it count as its calls.
  var isCallable: Bool { kind == "function" || kind == "method" || kind == "constructor" }

  /// Reports whether the symbol names a type that edges may point at.
  var isType: Bool {
    ["class", "struct", "interface", "enum", "type_alias", "namespace"].contains(kind)
  }
}
