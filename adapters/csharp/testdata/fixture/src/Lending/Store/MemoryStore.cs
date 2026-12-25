// A store that keeps every book in memory, for tests and small libraries.

using Lending.Domain;

namespace Lending.Store;

/// <summary>Keeps books in memory; nothing survives the process.</summary>
public sealed class MemoryStore : StoreBase, IDisposable
{
    /// <summary>Counts the stores made so far.</summary>
    private static int made;

    /// <summary>Counts the stores, once per process.</summary>
    static MemoryStore()
    {
        made = 0;
    }

    /// <summary>Makes a store that holds no books.</summary>
    public static MemoryStore Empty()
    {
        made++;
        return new MemoryStore();
    }

    /// <inheritdoc/>
    public override Book? Find(BookId id) => books.GetValueOrDefault(id);

    /// <inheritdoc cref="IStore.Save(Book)"/>
    public override void Save(Book book)
    {
        if (book.Title.Length == 0)
        {
            throw new LendingException("a book needs a title");
        }
        base.Save(book);
    }

    /// <summary>Returns the book with a catalogue number, or fails.</summary>
    /// <param name="id">The catalogue number.</param>
    /// <exception cref="KeyNotFoundException">The store holds no such book.</exception>
    public Book this[BookId id] => Find(id) ?? throw new KeyNotFoundException(id.ToString());

    /// <summary>Forgets every book.</summary>
    void IDisposable.Dispose() => books.Clear();
}
