// The parts of the compiler's symbol graph files that the adapter reads:
// declarations, their docs, fragments and signatures, and relationships.

import Foundation

/// Holds one symbol graph file: one module, or one module's extensions of
/// another module's types.
struct SymbolGraph: Decodable {
  /// Names the module.
  struct Module: Decodable {
    /// The module's name.
    var name: String
  }

  /// The module that declares the symbols.
  var module: Module
  /// The symbols.
  var symbols: [GraphSymbol]
  /// The relationships between symbols.
  var relationships: [GraphRelationship]
}

/// Holds one piece of a declaration as the compiler writes it.
struct Fragment: Decodable, Hashable {
  /// The piece's kind: keyword, identifier, typeIdentifier, text and so on.
  var kind: String
  /// The text.
  var spelling: String
  /// The USR of the symbol that a type identifier names.
  var preciseIdentifier: String?
}

/// Holds one symbol of a symbol graph.
struct GraphSymbol: Decodable {
  /// Names the symbol's kind, such as `swift.method`.
  struct Kind: Decodable {
    /// The kind's identifier.
    var identifier: String
  }

  /// Holds the symbol's USR.
  struct Identifier: Decodable {
    /// The USR.
    var precise: String
  }

  /// Holds one line of a doc comment.
  struct DocLine: Decodable {
    /// The line's text, without the comment marker.
    var text: String
  }

  /// Holds a doc comment.
  struct DocComment: Decodable {
    /// The comment's lines.
    var lines: [DocLine]
  }

  /// Holds where a declaration starts.
  struct Location: Decodable {
    /// Holds a line and a character, both counted from 0.
    struct Position: Decodable {
      /// The line, counted from 0.
      var line: Int
      /// The character, counted from 0.
      var character: Int
    }

    /// The file's URI.
    var uri: String
    /// The position of the declared name.
    var position: Position
  }

  /// Holds one parameter of a function's signature.
  struct Parameter: Decodable {
    /// The parameter's name inside the function.
    var name: String
    /// The parameter's fragments, from its name on.
    var declarationFragments: [Fragment]?
  }

  /// Holds a function's parameters and result.
  struct FunctionSignature: Decodable {
    /// The parameters.
    var parameters: [Parameter]?
    /// The result's fragments.
    var returns: [Fragment]?
  }

  /// Holds one generic parameter.
  struct GenericParameter: Decodable {
    /// The parameter's name.
    var name: String
  }

  /// Holds the generic parameters of a declaration.
  struct Generics: Decodable {
    /// The parameters.
    var parameters: [GenericParameter]?
  }

  /// Holds one availability entry, such as a deprecation.
  struct Availability: Decodable {
    /// The platform, or `*` for all.
    var domain: String?
    /// True when the declaration counts as deprecated on every platform.
    var isUnconditionallyDeprecated: Bool?
    /// The deprecation's message.
    var message: String?
    /// The version that deprecated it.
    var deprecated: Version?
  }

  /// Holds a version number.
  struct Version: Decodable {
    /// The major number.
    var major: Int
  }

  /// Holds what an extension's members know about the extension.
  struct Extension: Decodable {
    /// The module of the extended type.
    var extendedModule: String
  }

  /// The symbol's kind.
  var kind: Kind
  /// The symbol's USR.
  var identifier: Identifier
  /// The path from the module, such as `["Library", "borrow(_:for:)"]`.
  var pathComponents: [String]
  /// The doc comment.
  var docComment: DocComment?
  /// The declaration, in fragments.
  var declarationFragments: [Fragment]?
  /// The signature of a function.
  var functionSignature: FunctionSignature?
  /// The access level: open, public, package, internal, fileprivate or private.
  var accessLevel: String
  /// Where the declaration starts.
  var location: Location?
  /// The generic parameters.
  var swiftGenerics: Generics?
  /// The availability entries.
  var availability: [Availability]?
  /// The extension that declares the symbol, for a member of one.
  var swiftExtension: Extension?
}

/// Holds one relationship of a symbol graph.
struct GraphRelationship: Decodable {
  /// The relationship's kind, such as `memberOf` or `conformsTo`.
  var kind: String
  /// The USR of the symbol that the relationship starts at.
  var source: String
  /// The USR of the symbol that the relationship points at.
  var target: String
  /// The target's qualified name, when the target lives in another module.
  var targetFallback: String?
}

/// Reads every symbol graph file in a folder, sorted by file name.
func readSymbolGraphs(in folder: URL) throws -> [SymbolGraph] {
  let names = try FileManager.default.contentsOfDirectory(atPath: folder.path)
    .filter { $0.hasSuffix(".symbols.json") }
    .sorted()
  return try names.map { name in
    let data = try Data(contentsOf: folder.appendingPathComponent(name))
    return try JSONDecoder().decode(SymbolGraph.self, from: data)
  }
}
