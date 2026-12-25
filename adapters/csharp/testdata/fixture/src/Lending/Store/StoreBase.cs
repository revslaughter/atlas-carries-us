// The shared part of every store: a dictionary of books and the Saved event.

using Lending.Domain;

namespace Lending.Store;

/// <summary>Implements the parts of <see cref="IStore"/> that every store shares.</summary>
public abstract class StoreBase : IStore
{
    /// <summary>The books, by catalogue number.</summary>
    protected readonly Dictionary<BookId, Book> books = [];

    /// <inheritdoc/>
    public event EventHandler<Book>? Saved;

    /// <inheritdoc/>
    public abstract Book? Find(BookId id);

    /// <inheritdoc/>
    public virtual void Save(Book book)
    {
        books[book.Id] = book;
        Saved?.Invoke(this, book);
    }

    /// <inheritdoc/>
    public IEnumerable<Book> All => books.Values.OrderBy(b => b.Id.Value);
}
