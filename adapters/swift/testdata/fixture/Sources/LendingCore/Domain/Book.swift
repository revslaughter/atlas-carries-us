// The books of the library: their IDs, their state and their records.

/// Names one book.
public typealias BookID = String

/// The most loans that one member may hold at once.
public let maxLoans = 3

/// Counts the loans made since the process started.
nonisolated(unsafe) var loansMade = 0

/// Tells whether a book can go out.
public enum Status: String, Sendable {
  /// The book sits on the shelf.
  case available
  /// A member holds the book.
  case onLoan = "on loan"
  /// The book went missing.
  case lost
}

/// Holds one book of the library.
///
/// A book records its own state. Only ``Library`` changes it.
public struct Book: Equatable, CustomStringConvertible {
  /// The book's ID.
  public let id: BookID
  /// The book's title.
  public var title: String
  /// Whether the book can go out.
  public var status: Status = .available

  /// Makes a book that sits on the shelf.
  ///
  /// - Parameters:
  ///   - id: The book's ID.
  ///   - title: The book's title.
  public init(id: BookID, title: String) {
    self.id = id
    self.title = title
  }

  /// Describes the book for a person.
  public var description: String { "\(title) (\(status.rawValue))" }

  /// Marks the book as out.
  public mutating func lend() {
    status = .onLoan
  }

  /// Marks the book as back on the shelf.
  mutating func shelve() {
    status = .available
  }

  /// Holds the place of a book on a shelf.
  public struct Shelf: Hashable {
    /// The row, counted from the floor.
    public var row: Int
  }
}

/// Holds one loan: who holds which book.
public struct Loan: Sendable {
  /// The book on loan.
  public let book: BookID
  /// The member who holds it.
  public let member: String
}

/// A list of the cases that a search may filter on.
public indirect enum Filter {
  /// Matches books with this status.
  case status(Status)
  /// Matches books that both filters match.
  case both(Filter, Filter)
}

/// Joins two filters, so both must match.
public func && (lhs: Filter, rhs: Filter) -> Filter {
  .both(lhs, rhs)
}
