// The report commands: a group with two subcommands.

import ArgumentParser
import LendingCore

/// Groups the reports.
struct Report: ParsableCommand {
  /// Names the group's subcommands.
  static let configuration = CommandConfiguration(
    abstract: "Prints reports.",
    subcommands: [Overdue.self, ShelfCount.self])
}

/// Prints the books that are out.
struct Overdue: ParsableCommand {
  /// Prints one line per book on loan.
  mutating func run() throws {
    let store = MemoryStore()
    for book in store.items where book.status == .onLoan {
      print(book)
    }
  }
}

/// Prints how many books sit on the shelf.
struct ShelfCount: ParsableCommand {
  /// Prints the count.
  mutating func run() throws {
    print(MemoryStore().count(.available))
  }
}
