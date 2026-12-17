// The books and members of the library, as immutable records.

namespace Lending.Domain;

/// <summary>Identifies one book in the catalogue.</summary>
/// <param name="Value">The catalogue number.</param>
public readonly record struct BookId(int Value);

/// <summary>Identifies one member of the library.</summary>
/// <param name="Value">The membership number.</param>
public readonly record struct MemberId(int Value);

/// <summary>Describes one book that the library can lend.</summary>
/// <remarks>
/// A book stays the same while it sits in the store; <see cref="Library.Borrow(BookId, MemberId)"/>
/// makes a new <see cref="Loan"/> instead of changing the book.
/// </remarks>
/// <param name="Id">The book's catalogue number.</param>
/// <param name="Title">The title, as printed on the cover.</param>
/// <param name="Flags">What kind of book it is.</param>
public sealed record Book(BookId Id, string Title, BookFlags Flags = BookFlags.None)
{
    /// <summary>Reports whether members may take the book home.</summary>
    public bool Lendable => (Flags & BookFlags.ReferenceOnly) == 0;
}

/// <summary>Describes one member: a person who borrows books.</summary>
/// <param name="Id">The membership number.</param>
/// <param name="Name">The member's full name.</param>
public sealed record Member(MemberId Id, string Name);

/// <summary>Marks what kind of book a book is.</summary>
[Flags]
public enum BookFlags
{
    /// <summary>An ordinary book.</summary>
    None = 0,

    /// <summary>A book that stays in the reading room.</summary>
    ReferenceOnly = 1,

    /// <summary>A book for children.</summary>
    Children = 2,
}
