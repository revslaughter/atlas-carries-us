// A store that keeps books in memory, for tests and small libraries.

/// Keeps books in a dictionary.
public final class MemoryStore: ListingStore {
  /// The books, by ID.
  private var books: [BookID: Book] = [:]

  /// The number of stores made so far.
  public static var made = 0

  /// Makes a store that holds some books.
  public init(_ books: [Book] = []) {
    for book in books {
      save(book)
    }
    MemoryStore.made += 1
  }

  /// Finds one book, or throws ``LendingError/unknownBook(_:)``.
  public func find(_ id: BookID) throws -> Book {
    guard let book = books[id] else {
      throw LendingError.unknownBook(id)
    }
    return book
  }

  /// Saves one book.
  public func save(_ book: Book) {
    books[book.id] = book
  }

  /// Returns the book with an ID, or nothing.
  public subscript(id: BookID) -> Book? {
    books[id]
  }

  /// Every book, sorted by ID.
  public var items: [Book] {
    books.values.sorted { $0.id < $1.id }
  }

  /// Counts the books with one status.
  public func count(_ status: Status) -> Int {
    items.filter { $0.status == status }.count
  }

  /// Counts the books that a filter matches.
  public func count(_ filter: Filter) -> Int {
    switch filter {
    case .status(let status): return count(status)
    case .both(let a, let b): return min(count(a), count(b))
    }
  }
}

extension Array where Element == Book {
  /// Returns the books that can go out.
  public func available() -> [Book] {
    filter { $0.status == .available }
  }
}
