// Runs the adapter on the invented fixture: the golden file, the schema and
// named facts. Rewrite the golden file after a deliberate change with
// `UPDATE_GOLDEN=1 swift test --package-path adapters/swift`, then read the
// diff. The golden file holds the output of the pinned Linux toolchain.

import Foundation
import XCTest

@testable import AcuSwift

/// The folder of the adapter's package.
let adapterDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

/// The invented package that the tests map.
let fixtureDir = adapterDir.appendingPathComponent("testdata/fixture").path

/// The golden file.
let goldenPath = adapterDir.appendingPathComponent("testdata/golden/fixture.json").path

/// The project's schema of the data format.
let schemaPath = adapterDir.appendingPathComponent("../../schema/atlas.schema.json").standardized.path

/// The plugins that the fixture uses: all of them, with one prefix option.
let fixturePlugins: [JSON] = [
  .object([("plugin", .string("argument-parser"))]),
  .object([("plugin", .string("swift-main"))]),
  .object([
    ("plugin", .string("vapor")),
    ("options", .object([("prefixes", .array([.object([("inFunc", .string("mountAdmin")), ("prefix", .string("/v2"))])]))])),
  ]),
]

/// Maps the fixture once, as acu would ask, and keeps the result.
let fixtureResult: Result<JSON, Error> = Result {
  try extractDocument(
    request: .object([
      ("protocol", .int(1)),
      ("root", .string(fixtureDir)),
      ("repoRoot", .string(fixtureDir)),
      ("include", .array([])),
      ("exclude", .array([])),
      ("tests", .array([])),
      ("options", .object([("scratchPath", .string(NSTemporaryDirectory() + "acu-swift-fixture"))])),
      ("entryPoints", .array(fixturePlugins)),
    ]))
}

/// Returns the fixture's document, or fails the test.
func fixtureDoc() throws -> JSON {
  try fixtureResult.get()
}

/// Returns the IDs of the entries of one list of the document.
func ids(_ doc: JSON, _ list: String) -> [String] {
  (doc[list]?.array ?? []).compactMap { $0["id"]?.string }
}

/// Reports whether the document holds one edge.
func hasEdge(_ doc: JSON, _ kind: String, _ from: String, _ to: String) -> Bool {
  (doc["edges"]?.array ?? []).contains {
    $0["kind"]?.string == kind && $0["from"]?.string == from && $0["to"]?.string == to && $0["confidence"]?.string == "exact"
  }
}

/// Returns the item of one list with this ID.
func item(_ doc: JSON, _ list: String, _ id: String) -> JSON? {
  doc[list]?.array?.first { $0["id"]?.string == id }
}

/// Compares the output with the golden file, byte for byte.
final class GoldenTests: XCTestCase {
  /// The fixture's map equals testdata/golden/fixture.json.
  func testOutputMatchesTheGoldenFile() throws {
    let got = try fixtureDoc().pretty()
    if ProcessInfo.processInfo.environment["UPDATE_GOLDEN"] != nil {
      try got.write(toFile: goldenPath, atomically: true, encoding: .utf8)
    }
    let want = try String(contentsOfFile: goldenPath, encoding: .utf8)
    XCTAssertEqual(want, got, "the output differs from the golden file; run with UPDATE_GOLDEN=1 after a deliberate change")
  }

  /// A second run with the outputs of the first gives the same bytes.
  func testTwoRunsGiveTheSameBytes() throws {
    let first = try fixtureDoc().pretty()
    let second = try extractDocument(
      request: .object([
        ("protocol", .int(1)),
        ("root", .string(fixtureDir)),
        ("repoRoot", .string(fixtureDir)),
        ("options", .object([("scratchPath", .string(NSTemporaryDirectory() + "acu-swift-fixture")), ("skipBuild", .bool(true))])),
        ("entryPoints", .array(fixturePlugins)),
      ])
    ).pretty()
    XCTAssertEqual(first, second)
  }
}

/// Validates the output against schema/atlas.schema.json.
final class SchemaTests: XCTestCase {
  /// Every field has the shape that the schema asks for.
  func testOutputFollowsTheSchema() throws {
    let schema = try JSON.parse(Data(contentsOf: URL(fileURLWithPath: schemaPath)))
    XCTAssertEqual([], validate(try fixtureDoc(), schema, root: schema))
  }

  /// No two containers, symbols or entry points share an ID.
  func testIDsDiffer() throws {
    let doc = try fixtureDoc()
    let all = ids(doc, "containers") + ids(doc, "symbols") + ids(doc, "entryPoints")
    XCTAssertEqual(all.count, Set(all).count)
  }

  /// Every edge, test and handler names a container or symbol of the map.
  func testEdgesPointAtKnownIDs() throws {
    let doc = try fixtureDoc()
    let known = Set(ids(doc, "containers") + ids(doc, "symbols"))
    for e in doc["edges"]?.array ?? [] {
      XCTAssertTrue(known.contains(e["from"]?.string ?? ""), e.pretty())
      XCTAssertTrue(known.contains(e["to"]?.string ?? ""), e.pretty())
    }
    for e in doc["entryPoints"]?.array ?? [] {
      XCTAssertTrue(known.contains(e["handler"]?.string ?? ""), e.pretty())
    }
    for (key, _) in doc["tests"]?.object ?? [] {
      XCTAssertTrue(known.contains(key), key)
    }
  }
}

/// Named facts that must hold; each failure reads as a sentence.
final class FactTests: XCTestCase {
  /// The prefix of the core module's symbol IDs.
  let core = "swift:LendingCore#"

  /// Library.borrow calls Store.find through the protocol's requirement.
  func testBorrowCallsFindThroughTheStoreRequirement() throws {
    XCTAssertTrue(hasEdge(try fixtureDoc(), "calls", core + "Library.borrow(_:for:)", core + "Store.find(_:)"))
  }

  /// MemoryStore implements ListingStore, which refines Store and Catalog.
  func testConformancesGiveImplementsAndExtends() throws {
    let doc = try fixtureDoc()
    XCTAssertTrue(hasEdge(doc, "implements", core + "MemoryStore", core + "ListingStore"))
    XCTAssertTrue(hasEdge(doc, "extends", core + "ListingStore", core + "Store"))
    XCTAssertTrue(hasEdge(doc, "extends", core + "ListingStore", core + "Catalog"))
  }

  /// Staff extends Member, and its allowance overrides Member's.
  func testSubclassExtendsAndOverrides() throws {
    let doc = try fixtureDoc()
    XCTAssertTrue(hasEdge(doc, "extends", core + "Staff", core + "Member"))
    XCTAssertTrue(hasEdge(doc, "overrides", core + "Staff.allowance()", core + "Member.allowance()"))
  }

  /// Two overloads with one name get the file and line in their IDs.
  func testOverloadsGetTheirPlaceInTheID() throws {
    let all = ids(try fixtureDoc(), "symbols")
    XCTAssertTrue(all.contains(core + "MemoryStore.count(_:)@Sources/LendingCore/Storage/MemoryStore.swift:43"))
    XCTAssertTrue(all.contains(core + "MemoryStore.count(_:)@Sources/LendingCore/Storage/MemoryStore.swift:48"))
  }

  /// The kinds follow the declarations, with Swift's words in languageKind.
  func testKindsFollowTheDeclarations() throws {
    let doc = try fixtureDoc()
    let want: [(String, String, String)] = [
      ("Ledger", "class", "actor"),
      ("Store", "interface", "protocol"),
      ("Catalog.Item", "type_alias", "associated type"),
      ("Member.deinit", "method", "deinitializer"),
      ("Member.init(name:)", "constructor", "initializer"),
      ("Status.onLoan", "constant", "case"),
      ("Array", "namespace", "extension"),
      ("shelfMark(_:)", "macro", "macro"),
    ]
    for (id, kind, languageKind) in want {
      let s = item(doc, "symbols", core + id)
      XCTAssertEqual(s?["kind"]?.string, kind, id)
      XCTAssertEqual(s?["languageKind"]?.string, languageKind, id)
    }
  }

  /// DocC callouts fill params, returns and throws, and a symbol link resolves.
  func testDocCCalloutsFillTheDocFields() throws {
    let doc = try XCTUnwrap(item(try fixtureDoc(), "symbols", core + "Library.borrow(_:for:)")?["doc"])
    XCTAssertEqual(doc["params"]?["member"]?.string, "Who borrows it.")
    XCTAssertEqual(doc["returns"]?.string, "The new loan.")
    XCTAssertEqual(doc["throws"]?.array?.first?["text"]?.string?.hasPrefix("[LendingError](sym:swift:LendingCore#LendingError)"), true)
  }

  /// An @available deprecation fills the deprecated field.
  func testAvailableFillsDeprecated() throws {
    let doc = item(try fixtureDoc(), "symbols", core + "Library.lend(_:to:)")?["doc"]
    XCTAssertEqual(doc?["deprecated"]?.string, "Use borrow(_:for:).")
  }

  /// The module takes its doc from the root article of its .docc catalog.
  func testModuleDocComesFromTheCatalog() throws {
    let doc = item(try fixtureDoc(), "containers", "swift:mod:LendingCore")?["doc"]
    XCTAssertEqual(doc?["summary"]?.string, "Lends books to members and keeps track of loans.")
  }

  /// Vapor routes join the prefixes of grouped, group and a collection.
  func testVaporRoutesJoinTheirPrefixes() throws {
    let doc = try fixtureDoc()
    XCTAssertEqual(item(doc, "entryPoints", "http:GET /api/books/:id")?["handler"]?.string, "swift:lendd#showBook(_:)")
    XCTAssertEqual(item(doc, "entryPoints", "http:POST /admin/reset")?["handler"]?.string, "swift:lendd#reset(_:)")
    XCTAssertEqual(item(doc, "entryPoints", "http:DELETE /api/loans/:id")?["handler"]?.string, "swift:lendd#LoanController.remove(_:)")
    XCTAssertEqual(item(doc, "entryPoints", "http:GET /health")?["inline"], .bool(true))
  }

  /// The prefixes option adds a prefix to the routes of a named function.
  func testThePrefixesOptionAddsAPrefix() throws {
    XCTAssertNotNil(item(try fixtureDoc(), "entryPoints", "http:GET /v2/admin/stats"))
  }

  /// ArgumentParser commands join their names from the root command.
  func testCommandNamesJoinFromTheRoot() throws {
    let doc = try fixtureDoc()
    XCTAssertEqual(item(doc, "entryPoints", "cli:lendctl borrow")?["handler"]?.string, "swift:lendctl#Borrow.run()")
    XCTAssertEqual(item(doc, "entryPoints", "cli:lendctl report shelf-count")?["handler"]?.string, "swift:lendctl#ShelfCount.run()")
    XCTAssertNil(item(doc, "entryPoints", "cli:lendctl report"), "a group without run() is no entry point")
  }

  /// A @main type with its own main() is one entry point named after its module.
  func testMainTypeGivesOneEntry() throws {
    XCTAssertEqual(item(try fixtureDoc(), "entryPoints", "cli:lendd")?["handler"]?.string, "swift:lendd#LendDaemon.main()")
  }

  /// XCTest methods and Swift Testing functions record what they use.
  func testBothTestLibrariesCount() throws {
    let tests = try XCTUnwrap(try fixtureDoc()["tests"])
    let borrow = (tests[core + "Library.borrow(_:for:)"]?.array ?? []).compactMap { $0["name"]?.string }
    XCTAssertTrue(borrow.contains("LendingCoreTests.LibraryTests/testBorrow"))
    let reason = (tests[core + "Policy.reason(_:_:)"]?.array ?? []).compactMap { $0["name"]?.string }
    XCTAssertTrue(reason.contains("LendingCoreTests.PolicyTests/bookOnLoanFails()"))
    let find = (tests[core + "MemoryStore.find(_:)"]?.array ?? []).compactMap { $0["name"]?.string }
    XCTAssertTrue(find.contains("LendingCoreTests/storeFindsSavedBook()"))
    let helper = (tests[core + "Book.init(id:title:)"]?.array ?? []).compactMap { $0["name"]?.string }
    XCTAssertFalse(helper.contains { $0.hasSuffix("testHelper(_:)") }, "a test method with parameters is no test")
  }

  /// Outside modules go to the unit's externalImports.
  func testOutsideModulesGoToExternalImports() throws {
    let unit = item(try fixtureDoc(), "containers", "swift:dir:lendd")
    XCTAssertEqual(unit?["externalImports"], .array([.string("Vapor")]))
  }
}

/// Runs the adapter as a program, as acu does.
final class CommandTests: XCTestCase {
  /// A request for an unknown plugin fails and names the known ones.
  func testAnUnknownPluginFailsWithTheKnownNames() throws {
    XCTAssertThrowsError(
      try extractDocument(
        request: .object([
          ("protocol", .int(1)), ("root", .string(fixtureDir)),
          ("options", .object([("skipBuild", .bool(true))])),
          ("entryPoints", .array([.object([("plugin", .string("rails"))])])),
        ]))
    ) { error in
      XCTAssertTrue("\(error)".contains("argument-parser, swift-main, vapor"), "\(error)")
    }
  }

  /// A request with another protocol fails.
  func testAnotherProtocolFails() {
    XCTAssertThrowsError(try extractDocument(request: .object([("protocol", .int(2)), ("root", .string(fixtureDir))])))
  }
}
