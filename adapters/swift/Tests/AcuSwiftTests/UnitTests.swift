// Tests of the adapter's small parts: doc comments, the lexer, globs and names.

import XCTest

@testable import AcuSwift

/// Tests of the doc comment reader.
final class DocTests: XCTestCase {
  /// The first sentence ends at a full stop, not inside an abbreviation.
  func testFirstSentenceSkipsAbbreviations() {
    XCTAssertEqual(firstSentence("Reads a book, e.g. a novel. Then more."), "Reads a book, e.g. a novel.")
  }

  /// A symbol link becomes a link to the symbol, or code when it resolves to nothing.
  func testSymbolLinks() {
    let text = inlineMarkdown("See ``Store/find(_:)`` and ``Nothing``.") { $0 == "Store/find(_:)" ? "swift:M#Store.find(_:)" : nil }
    XCTAssertEqual(text, "See [find(_:)](sym:swift:M#Store.find(_:)) and `Nothing`.")
  }

  /// Callouts leave the description and fill their fields.
  func testCalloutsFillFields() {
    let doc = normalizeDoc("Does a thing.\n\n- Parameter x: The input.\n- Returns: The output.\n- Note: Be careful.", deprecated: nil) {
      _ in nil
    }
    XCTAssertEqual(doc["params"]?["x"]?.string, "The input.")
    XCTAssertEqual(doc["returns"]?.string, "The output.")
    XCTAssertEqual(doc["tags"]?.array?.first?["name"]?.string, "Note")
    XCTAssertEqual(doc["description"]?.array?.count, 1)
  }
}

/// Tests of the lexer.
final class LexerTests: XCTestCase {
  /// Strings, attributes and nested comments give the right tokens.
  func testTokens() {
    let tokens = Lexer.tokens("@main /* a /* b */ c */ let x = \"on loan\" // done\n#if os(Linux)")
    XCTAssertEqual(tokens.map(\.text), ["@main", "let", "x", "=", "\"on loan\"", "#if", "os", "(", "Linux", ")"])
    XCTAssertEqual(tokens[4].value, "on loan")
    XCTAssertTrue(tokens[5].newlineBefore)
  }

  /// A string with interpolation has no value.
  func testInterpolationHasNoValue() {
    let tokens = Lexer.tokens("let s = \"a \\(b) c\"")
    XCTAssertNil(tokens.last?.value)
  }
}

/// Tests of the glob matcher.
final class GlobTests: XCTestCase {
  /// The globs match as the other adapters' globs do.
  func testGlobs() {
    XCTAssertTrue(matchesAny("Sources/A/B.swift", ["Sources/**"]))
    XCTAssertTrue(matchesAny("Sources/A/B.swift", ["**/B.swift"]))
    XCTAssertTrue(matchesAny("B.swift", ["**/B.swift"]))
    XCTAssertFalse(matchesAny("Sources/A/B.swift", ["Sources/*.swift"]))
    XCTAssertTrue(matchesAny("Sources/B.swift", ["Sources/?.swift"]))
  }
}

/// Tests of the names that the plugins make.
final class NameTests: XCTestCase {
  /// ArgumentParser's default command name is the type's name in kebab case.
  func testKebabCase() {
    XCTAssertEqual(Extractor.kebab("ShelfCount"), "shelf-count")
    XCTAssertEqual(Extractor.kebab("HTTPServer"), "http-server")
    XCTAssertEqual(Extractor.kebab("Math"), "math")
  }
}
