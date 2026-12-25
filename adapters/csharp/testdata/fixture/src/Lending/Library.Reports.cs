// The report part of the library: counts and totals over the loans.

using Lending.Domain;

namespace Lending;

public partial class Library
{
    /// <summary>The number of loans made since the library opened.</summary>
    private int made;

    /// <summary>Counts the open loans of one member.</summary>
    /// <param name="member">The member.</param>
    public int CountOpen(MemberId member) => OpenLoans.Count(l => l.Member.Id == member);

    /// <summary>Adds up the fees of late loans.</summary>
    /// <param name="fee">The fee per late loan.</param>
    public Money LateFees(Money fee)
    {
        Money total = 0m;
        foreach (var loan in OpenLoans.Where(l => l.IsOverdue(clock.GetUtcNow())))
        {
            total = total + fee;
        }
        return total;
    }

    partial void OnLent(Loan loan) => made++;
}
