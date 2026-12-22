// A book of the library.
package org.example.lending;

/// One book: its [BookId], its title and its [Status].
///
/// A book sorts by title. To lend one, see [Library#borrow(BookId)].
///
/// ```java
/// Book b = new Book(new BookId("b-1"), "Dune", Status.ON_SHELF);
/// ```
///
/// @param id the book's ID
/// @param title the title, as printed
/// @param status where the book sits
public record Book(BookId id, String title, Status status) implements Comparable<Book> {
    /// Checks that the title holds text.
    ///
    /// @throws IllegalArgumentException when the title is blank
    public Book {
        if (title.isBlank()) {
            throw new IllegalArgumentException("a book needs a title");
        }
    }

    /// Returns a copy of this book with another status.
    ///
    /// @param next the new status
    /// @return the copy
    public Book with(Status next) {
        return new Book(id, title, next);
    }

    @Override
    public int compareTo(Book other) {
        return title.compareTo(other.title);
    }
}
