// The lendctl command: the library from a shell.

import ArgumentParser
import LendingCore

/// Runs the library from a shell.
@main
struct LendCtl: ParsableCommand {
  /// Names the command and its subcommands.
  static let configuration = CommandConfiguration(
    commandName: "lendctl",
    abstract: "Runs the library from a shell.",
    subcommands: [Borrow.self, Report.self])
}

/// Opens the library that every command uses.
func openLibrary() -> Library {
  Library(store: MemoryStore([Book(id: "b1", title: "Dune")]))
}

/// Lends one book.
struct Borrow: ParsableCommand {
  /// The book to lend.
  @Argument var book: String = ""
  /// Who borrows it.
  @Option var member: String = "ann"

  /// Lends the book and prints the loan.
  mutating func run() throws {
    let loan = try openLibrary().borrow(book, for: Member(name: member))
    print(loan.book)
  }
}
