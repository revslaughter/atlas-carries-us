// Swift Testing tests of the policy.

import Testing
@testable import LendingCore

/// Tests the policy with Swift Testing.
@Suite struct PolicyTests {
  /// Checks that a book on loan cannot go out.
  @Test func bookOnLoanFails() {
    var book = Book(id: "b1", title: "Dune")
    book.lend()
    #expect(Policy.reason(book, Member(name: "ann")) == .out)
  }
}

/// Checks that a store finds what it saved.
@Test("A store finds a saved book")
func storeFindsSavedBook() throws {
  let store = MemoryStore()
  store.save(Book(id: "b2", title: "Emma"))
  #expect(try store.find("b2").title == "Emma")
}
