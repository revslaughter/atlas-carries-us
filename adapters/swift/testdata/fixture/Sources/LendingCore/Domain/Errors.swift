// The errors that the lending rules throw.

/// Says why a loan failed.
public enum LendingError: Error, Equatable {
  /// No book has the ID.
  case unknownBook(BookID)
  /// The book is out already.
  case notAvailable(BookID)
  /// The member holds too many books.
  case tooMany(member: String)
}

extension LendingError: CustomStringConvertible {
  /// Describes the error for a person.
  public var description: String {
    switch self {
    case .unknownBook(let id): return "no book \(id)"
    case .notAvailable(let id): return "book \(id) is out"
    case .tooMany(let member): return "\(member) holds too many books"
    }
  }
}
