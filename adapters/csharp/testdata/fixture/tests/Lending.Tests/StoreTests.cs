// NUnit tests of the store in memory.

using Lending.Domain;
using Lending.Store;
using NUnit.Framework;

namespace Lending.Tests;

/// <summary>Checks <see cref="MemoryStore"/>.</summary>
[TestFixture]
public class StoreTests
{
    /// <summary>An empty store finds nothing.</summary>
    [Test]
    public void EmptyStoreFindsNothing() => Assert.That(MemoryStore.Empty().Find(new BookId(1)), Is.Null);

    /// <summary>A book without a title never enters the store.</summary>
    /// <param name="title">The title.</param>
    [TestCase("")]
    public void RefusesABookWithoutATitle(string title) =>
        Assert.Throws<LendingException>(() => MemoryStore.Empty().Save(new Book(new BookId(3), title)));
}
