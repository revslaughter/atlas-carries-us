// An amount of money, for the fees of late loans.

namespace Lending.Domain;

/// <summary>Holds an amount of money in the library's currency.</summary>
/// <param name="amount">The amount, in whole units and cents.</param>
public readonly struct Money(decimal amount)
{
    /// <summary>The currency of every amount.</summary>
    public const string Currency = "EUR";

    /// <summary>The amount.</summary>
    public decimal Amount { get; } = amount;

    /// <summary>Adds two amounts.</summary>
    /// <param name="a">The first amount.</param>
    /// <param name="b">The second amount.</param>
    /// <returns>The sum.</returns>
    public static Money operator +(Money a, Money b) => new(a.Amount + b.Amount);

    /// <summary>Turns a number into an amount.</summary>
    /// <param name="amount">The number.</param>
    public static implicit operator Money(decimal amount) => new(amount);

    /// <inheritdoc/>
    public override string ToString() => $"{Amount} {Currency}";
}
