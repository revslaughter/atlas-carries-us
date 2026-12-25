// The storage contract: what the library needs from a store of books.

using Lending.Domain;

namespace Lending.Store;

/// <summary>Keeps the books of the library.</summary>
/// <remarks>
/// <para>The library reaches every book through this contract, so a test can give it a store in memory.</para>
/// <list type="bullet">
/// <item><description><see cref="MemoryStore"/> keeps books in memory.</description></item>
/// <item><description>Other stores may keep them in a database.</description></item>
/// </list>
/// </remarks>
public interface IStore
{
    /// <summary>Finds a book by its catalogue number.</summary>
    /// <param name="id">The catalogue number.</param>
    /// <returns>The book, or <see langword="null"/> when the store holds none.</returns>
    Book? Find(BookId id);

    /// <summary>Saves a book, new or changed.</summary>
    /// <param name="book">The book.</param>
    void Save(Book book);

    /// <summary>Every book, in catalogue order.</summary>
    IEnumerable<Book> All { get; }

    /// <summary>Tells listeners that a book changed.</summary>
    event EventHandler<Book>? Saved;
}
