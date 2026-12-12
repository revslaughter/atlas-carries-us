// The storage contract: what the lending rules need from a store.

/// Finds and saves books.
///
/// The rules call a store only through this protocol, so any store works.
public protocol Store: AnyObject {
  /// Finds one book.
  ///
  /// - Parameter id: The book's ID.
  /// - Returns: The book.
  /// - Throws: ``LendingError/unknownBook(_:)`` when no book has the ID.
  func find(_ id: BookID) throws -> Book

  /// Saves one book, in place of the book with its ID.
  func save(_ book: Book)

  /// Returns the book with an ID, or nothing.
  subscript(id: BookID) -> Book? { get }
}

/// Lists items of one kind.
public protocol Catalog {
  /// The kind of item that the catalog lists.
  associatedtype Item

  /// Every item, in a fixed order.
  var items: [Item] { get }
}

/// A store that lists its books too.
public protocol ListingStore: Store, Catalog where Item == Book {}
