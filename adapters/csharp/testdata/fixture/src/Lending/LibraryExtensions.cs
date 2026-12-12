// Helpers on loans and libraries: an extension method and an extension block.

using Lending.Domain;

namespace Lending;

/// <summary>Adds questions about loans and libraries.</summary>
public static class LibraryExtensions
{
    /// <summary>Reports whether a loan ran past its due day.</summary>
    /// <param name="loan">The loan.</param>
    /// <param name="now">The time to compare with.</param>
    public static bool IsOverdue(this Loan loan, DateTimeOffset now) => loan.State == LoanState.Open && now > loan.Due;

    extension(Library library)
    {
        /// <summary>Reports whether the library lends nothing at the moment.</summary>
        public bool IsQuiet => library.OpenLoans.Count == 0;

        /// <summary>Lends the first book of the store to a member.</summary>
        /// <param name="member">The member.</param>
        public Loan BorrowFirst(Member member) => library.Borrow(library.Store.All.First(), member);
    }
}
