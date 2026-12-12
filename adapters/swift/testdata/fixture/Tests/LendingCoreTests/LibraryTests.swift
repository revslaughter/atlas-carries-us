// XCTest tests of the lending rules.

import XCTest
@testable import LendingCore

/// Tests the library with XCTest.
final class LibraryTests: XCTestCase {
  /// Checks that a book goes out once.
  func testBorrow() throws {
    let library = Library(store: MemoryStore([Book(id: "b1", title: "Dune")]))
    try library.borrow("b1", for: Member(name: "ann"))
    XCTAssertThrowsError(try library.borrow("b1", for: Member(name: "bob")))
  }

  /// Checks that staff may borrow more.
  func testStaffAllowance() {
    XCTAssertEqual(Staff(name: "sam").allowance(), maxLoans + 2)
  }

  /// Builds a library; not a test, because it takes an argument.
  func testHelper(_ books: [Book]) -> Library {
    Library(store: MemoryStore(books))
  }
}
