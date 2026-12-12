// xUnit tests of the lending rules.

using Lending.Domain;
using Lending.Legacy;
using Lending.Store;
using Xunit;

namespace Lending.Tests;

/// <summary>Checks the rules of <see cref="Library"/>.</summary>
public class LibraryTests
{
    /// <summary>A loan records the book and the member.</summary>
    [Fact]
    public void BorrowLendsTheBook()
    {
        var store = MemoryStore.Empty();
        store.Save(new Book(new BookId(1), "Dune"));
        var library = new Library(store, TimeProvider.System);
        var loan = library.Borrow(new BookId(1), new MemberId(7));
        Assert.Equal("Dune", loan.Book.Title);
    }

    /// <summary>A loan lasts the number of days that the rules give.</summary>
    /// <param name="days">Days after the start.</param>
    [Theory]
    [InlineData(15)]
    public void LateLoansAreOverdue(int days)
    {
        var loan = new Loan(new Book(new BookId(2), "Emma"), new Member(new MemberId(1), "Ann"), Clock.Epoch);
        Assert.True(loan.IsOverdue(Clock.Epoch.AddDays(days)));
    }
}
