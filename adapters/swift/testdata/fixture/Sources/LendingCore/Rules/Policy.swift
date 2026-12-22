// The rules that a loan must pass, apart from the library that applies them.

/// Holds the checks that a loan must pass.
public struct Policy {
  /// Says why a check failed, in a word.
  public enum Reason: String {
    /// The book is out.
    case out
    /// The member holds too many books.
    case full
  }

  /// Checks that a member may borrow a book.
  ///
  /// - Throws: ``LendingError/notAvailable(_:)`` or ``LendingError/tooMany(member:)``.
  public static func check(_ book: Book, for member: Member) throws {
    if let reason = reason(book, member) {
      switch reason {
      case .out: throw LendingError.notAvailable(book.id)
      case .full: throw LendingError.tooMany(member: member.name)
      }
    }
  }

  /// Returns why a loan fails, or nothing.
  static func reason(_ book: Book, _ member: Member) -> Reason? {
    if book.status != .available { return .out }
    if member.allowance() <= 0 { return .full }
    return nil
  }
}

extension Library {
  /// Tells whether a member may borrow a book now.
  public func canBorrow(_ id: BookID, for member: Member) -> Bool {
    guard let book = store[id] else { return false }
    return Policy.reason(book, member) == nil
  }
}

/// Writes a shelf mark, such as `R3`, at compile time.
@freestanding(expression)
public macro shelfMark(_ row: Int) -> String = #externalMacro(module: "LendingMacros", type: "ShelfMarkMacro")
