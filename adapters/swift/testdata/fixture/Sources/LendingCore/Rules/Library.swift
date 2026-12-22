// The lending rules: who may borrow which book.

/// Applies the lending rules to one store.
///
/// Use it like this:
///
/// ```swift
/// let library = Library(store: MemoryStore())
/// let loan = try library.borrow("b1", for: Member(name: "ann"))
/// ```
///
/// - Note: A library holds no state but its store and its ledger.
/// - Important: Call ``borrow(_:for:)`` and ``giveBack(_:)`` from one task.
public final class Library {
  /// The store that holds the books.
  public let store: Store
  /// The record of every loan.
  public let ledger = Ledger()

  /// Wraps a store.
  ///
  /// - Parameter store: The store to lend from.
  public init(store: Store) {
    self.store = store
  }

  /// Lends a book to a member.
  ///
  /// The member must have room for one more loan; see ``Policy``.
  ///
  /// - Parameters:
  ///   - id: The book to lend.
  ///   - member: Who borrows it.
  /// - Returns: The new loan.
  /// - Throws: ``LendingError`` when the book is out or the member holds too many.
  @discardableResult
  public func borrow(_ id: BookID, for member: Member) throws -> Loan {
    var book = try store.find(id)
    try Policy.check(book, for: member)
    book.lend()
    store.save(book)
    let loan = Loan(book: id, member: member.name)
    member.loans.append(loan)
    loansMade += 1
    return loan
  }

  /// Takes a book back.
  public func giveBack(_ id: BookID) throws {
    var book = try store.find(id)
    book.shelve()
    store.save(book)
  }

  /// Records a loan in the ledger, and returns how many the member holds.
  public func record(_ loan: Loan) async -> Int {
    await ledger.record(loan)
    return await ledger.loans(of: loan.member).count
  }

  /// Lends a book, the old way.
  @available(*, deprecated, message: "Use borrow(_:for:).")
  public func lend(_ id: BookID, to name: String) throws -> Loan {
    try borrow(id, for: Member(name: name))
  }

  /// Returns the first item of a list that a test accepts.
  public static func first<T>(_ items: [T], where test: (T) -> Bool) -> T? {
    items.first(where: test)
  }
}
