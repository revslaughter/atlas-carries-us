// The lending rules: who may borrow which book, and for how long.

using Lending.Domain;
using Lending.Store;

namespace Lending;

/// <summary>Decides whether a member may borrow a book.</summary>
/// <param name="loan">The loan that the member asks for.</param>
public delegate bool LoanFilter(Loan loan);

/// <summary>Applies the lending rules to the books of a store.</summary>
/// <remarks>
/// The library keeps open loans in memory. It reaches every book through
/// <see cref="IStore"/>.
///
/// See <see href="https://example.org/rules">the rules</see> for the policy.
/// </remarks>
/// <param name="store">The store that holds the books.</param>
/// <param name="clock">The clock that dates each loan.</param>
public partial class Library(IStore store, TimeProvider clock)
{
    /// <summary>The loans that members have not returned yet.</summary>
    private readonly List<Loan> loans = [];

    /// <summary>Tells listeners about each new loan.</summary>
    public event EventHandler<Loan>? Lent;

    /// <summary>The store behind the library.</summary>
    public IStore Store => store;

    /// <summary>The open loans, oldest first.</summary>
    public IReadOnlyList<Loan> OpenLoans
    {
        get
        {
            return loans.Where(IsOpen).OrderBy(l => l.Start).ToList();
        }
    }

    /// <summary>Lends a book to a member.</summary>
    /// <param name="bookId">The book's catalogue number.</param>
    /// <param name="memberId">The member's number.</param>
    /// <returns>The new loan.</returns>
    /// <exception cref="LendingException">The store holds no such book.</exception>
    public Loan Borrow(BookId bookId, MemberId memberId)
    {
        var book = store.Find(bookId) ?? throw new LendingException($"no book {bookId.Value}");
        return Borrow(book, new Member(memberId, "member " + memberId.Value));
    }

    /// <summary>Lends a book to a member, both known.</summary>
    /// <param name="book">The book.</param>
    /// <param name="member">The member.</param>
    /// <returns>The new loan.</returns>
    public Loan Borrow(Book book, Member member)
    {
        Loan Start() => new(book, member, clock.GetUtcNow());
        var loan = Start();
        loans.Add(loan);
        store.Save(book);
        OnLent(loan);
        Lent?.Invoke(this, loan);
        return loan;
    }

    /// <summary>Takes a book back.</summary>
    /// <param name="loan">The loan to close.</param>
    public void Return(Loan loan) => loan.State = LoanState.Returned;

    /// <summary>Lends the book again for another term.</summary>
    /// <param name="loan">The loan to renew.</param>
    [Obsolete("Borrow the book again instead.")]
    public Loan Renew(Loan loan) => Borrow(loan.Book, loan.Member);

    /// <summary>Lists the loans that a filter accepts.</summary>
    /// <param name="filter">The filter, such as <c>IsOpen</c>.</param>
    public IEnumerable<Loan> Where(LoanFilter filter) => loans.Where(l => filter(l));

    /// <summary>Reports whether a loan is still open.</summary>
    /// <param name="loan">The loan.</param>
    private static bool IsOpen(Loan loan) => loan.State == LoanState.Open;

    /// <summary>Runs after each loan; the report part of the class fills it in.</summary>
    /// <param name="loan">The new loan.</param>
    partial void OnLent(Loan loan);

    /// <summary>Holds the numbers that the rules use.</summary>
    public static class Rules
    {
        /// <summary>The most books that one member may hold at once.</summary>
        public const int MaxLoans = 5;
    }
}
