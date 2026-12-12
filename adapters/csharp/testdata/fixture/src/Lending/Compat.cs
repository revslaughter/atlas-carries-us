// Names that older callers still use, in two namespaces of one file.

using Lending.Domain;

namespace Lending.Compat
{
    /// <summary>Lends books under the names of version 1.</summary>
    /// <param name="library">The library that does the work.</param>
    public sealed class LegacyLibrary(Library library)
    {
        /// <summary>Lends a book; version 1 called it Checkout.</summary>
        /// <param name="book">The book's number.</param>
        /// <param name="member">The member's number.</param>
        public Loan Checkout(int book, int member) => library.Borrow(new BookId(book), new MemberId(member));
    }
}

namespace Lending.Legacy
{
    /// <summary>Holds the clock of version 1, which the tests still use.</summary>
    internal static class Clock
    {
        /// <summary>The time that version 1 used for every loan.</summary>
        public static DateTimeOffset Epoch => new(2020, 1, 1, 0, 0, 0, TimeSpan.Zero);
    }
}
