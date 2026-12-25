// One loan of a book to a member, and the states it moves through.

namespace Lending.Domain;

/// <summary>Records that a member took a book home.</summary>
/// <example>
/// Lend a book for two weeks:
/// <code>
/// var loan = new Loan(book, member, now);
/// var due = loan.Due;
/// </code>
/// </example>
public sealed class Loan
{
    /// <summary>The number of days a loan lasts.</summary>
    public const int Days = 14;

    /// <summary>Starts a loan of a book to a member.</summary>
    /// <param name="book">The book that the member takes.</param>
    /// <param name="member">The member.</param>
    /// <param name="start">When the loan starts.</param>
    /// <exception cref="LendingException">The book stays in the reading room.</exception>
    public Loan(Book book, Member member, DateTimeOffset start)
    {
        if (!book.Lendable)
        {
            throw new LendingException($"{book.Title} stays in the reading room");
        }
        Book = book;
        Member = member;
        Start = start;
    }

    /// <summary>The book on loan.</summary>
    public Book Book { get; }

    /// <summary>The member who borrowed it.</summary>
    public Member Member { get; }

    /// <summary>When the loan started.</summary>
    public DateTimeOffset Start { get; }

    /// <summary>Where the loan stands now.</summary>
    public LoanState State { get; set; } = LoanState.Open;

    /// <summary>The day the member must return the book.</summary>
    /// <value>The start plus <see cref="Days"/> days.</value>
    public DateTimeOffset Due => Start.AddDays(Days);
}

/// <summary>Lists the states of a loan.</summary>
public enum LoanState
{
    /// <summary>The member has the book.</summary>
    Open,

    /// <summary>The member brought the book back.</summary>
    Returned = 2,

    /// <summary>Nobody knows where the book went.</summary>
    Lost,
}

/// <summary>Reports a loan that the rules refuse.</summary>
/// <param name="message">Why the rules refuse it.</param>
public class LendingException(string message) : Exception(message);
