// MSTest tests of amounts of money.

using Lending.Domain;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace Lending.Tests;

/// <summary>Checks <see cref="Money"/>.</summary>
[TestClass]
public class MoneyTests
{
    /// <summary>Two amounts add up.</summary>
    [TestMethod]
    public void AmountsAddUp()
    {
        Money a = 1.5m;
        Assert.AreEqual(3m, (a + a).Amount);
    }
}
