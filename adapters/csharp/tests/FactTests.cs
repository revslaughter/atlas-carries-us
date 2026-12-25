// Named facts about the fixture's map: edges, entry points, tests, kinds
// and docs that must hold. Each name reads as a sentence, so a failure says
// what broke.

namespace Acu.Adapter.CSharp.Tests;

/// <summary>Checks named facts of the fixture's map.</summary>
public static class FactTests
{
    /// <summary>The fixture's map.</summary>
    private static Document D => FixtureTests.Map.Value;

    /// <summary>Lists the test cases of this class.</summary>
    public static IEnumerable<(string, Action)> Cases() =>
    [
        ("a call through an interface points at the interface member", () =>
            Edge("calls", "cs:Lending#Library.Borrow", "cs:Lending.Store#IStore.Find")),
        ("a second overload takes @file:line in its ID", () =>
            Edge("calls", "cs:Lending#Library.Borrow", "cs:Lending#Library.Borrow@src/Lending/Library.cs:56")),
        ("a local function's calls count for the method around it", () =>
            Edge("calls", "cs:Lending#Library.Borrow@src/Lending/Library.cs:56", "cs:Lending.Domain#Loan.Loan")),
        ("a base call reaches the base method", () =>
            Edge("calls", "cs:Lending.Store#MemoryStore.Save", "cs:Lending.Store#StoreBase.Save")),
        ("a class extends its base class, which implements the interface", () =>
        {
            Edge("extends", "cs:Lending.Store#MemoryStore", "cs:Lending.Store#StoreBase");
            Edge("implements", "cs:Lending.Store#StoreBase", "cs:Lending.Store#IStore");
        }),
        ("an override points at the member it overrides", () =>
            Edge("overrides", "cs:Lending.Store#MemoryStore.Find", "cs:Lending.Store#StoreBase.Find")),
        ("an operator and an extension method count as calls", () =>
        {
            Edge("calls", "cs:Lending#Library.LateFees", "cs:Lending.Domain#Money.operator +");
            Edge("calls", "cs:Lending#Library.LateFees", "cs:Lending#LibraryExtensions.IsOverdue");
        }),
        ("a property read counts as a call of the property", () =>
            Edge("calls", "cs:Lending#Library.CountOpen", "cs:Lending#Library.OpenLoans")),
        ("a method group passed as a handler counts as an exact call", () =>
            Edge("calls", "cs:Lending.Web.Routes#BookRoutes.MapBooks", "cs:Lending.Web.Routes#BookRoutes.GetBook")),
        ("parameter, result and field types make edges", () =>
        {
            Edge("param_type", "cs:Lending#Library.Where", "cs:Lending#LoanFilter");
            Edge("return_type", "cs:Lending.Store#IStore.Find", "cs:Lending.Domain#Book");
            Edge("field_type", "cs:Lending.Store#StoreBase.books", "cs:Lending.Domain#BookId");
        }),
        ("a using between namespaces makes an imports edge between units", () =>
            Edge("imports", "cs:ns:lendctl/Lending.Cli", "cs:ns:Lending/Lending.Store")),
        ("a partial class makes one symbol, and each of its files a container", () =>
        {
            Check.Equal(1, D.Symbols.Count(s => s.Id == "cs:Lending#Library"), "symbols named cs:Lending#Library");
            var count = Symbol("cs:Lending#Library.CountOpen");
            Check.Equal("src/Lending/Library.Reports.cs", count.Location.Path, "the file of CountOpen");
            Check.Equal("cs:Lending#Library", count.Parent, "the parent of CountOpen");
            Check.True(D.Containers.Any(c => c.Id == "cs:file:src/Lending/Library.Reports.cs"), "the second file of Library has a container");
        }),
        ("a partial method makes one symbol that the code calls", () =>
            Edge("calls", "cs:Lending#Library.Borrow@src/Lending/Library.cs:56", "cs:Lending#Library.OnLent")),
        ("Compile Remove keeps a file off the map", () =>
            Check.True(!D.Symbols.Any(s => s.Id.StartsWith("cs:Lending.Drafts#", StringComparison.Ordinal)), "no symbol comes from Drafts/")),
        ("the C# words travel in languageKind", () =>
        {
            Kind("cs:Lending.Domain#Book", "class", "record");
            Kind("cs:Lending.Domain#BookId", "struct", "record struct");
            Kind("cs:Lending.Domain#LendingException", "class", "exception");
            Kind("cs:Lending#LoanFilter", "type", "delegate");
            Kind("cs:Lending#LibraryExtensions.IsOverdue", "method", "extension method");
            Kind("cs:Lending#LibraryExtensions.BorrowFirst", "method", "extension method");
            Kind("cs:Lending#LibraryExtensions.IsQuiet", "property", "extension property");
            Kind("cs:Lending.Domain#Money.implicit operator Money", "method", "conversion operator");
            Kind("cs:Lending.Store#MemoryStore.this[]", "property", "indexer");
            Kind("cs:Lending.Store#MemoryStore.MemoryStore", "constructor", "static constructor");
            Kind("cs:Lending.Domain#BookFlags.ReferenceOnly", "constant", "enum member");
            Kind("cs:Lending#Library.Library", "constructor", "primary constructor");
            Kind("cs:<global>#Main", "function", "top-level statements");
        }),
        ("modifiers and attributes come as written", () =>
        {
            var lib = Symbol("cs:Lending#Library");
            Check.Equal("partial public", string.Join(" ", lib.Modifiers ?? []), "the modifiers of Library");
            var controller = Symbol("cs:Lending.Web.Controllers#MembersController");
            Check.Equal("[ApiController] [Route(\"api/[controller]\")]", string.Join(" ", controller.Annotations ?? []), "the attributes of MembersController");
        }),
        ("inheritdoc copies the doc, and a tag says from where", () =>
        {
            var find = Symbol("cs:Lending.Store#MemoryStore.Find");
            Check.Equal("Finds a book by its catalogue number.", find.Doc?.Summary, "the summary of MemoryStore.Find");
            Check.True(find.Doc?.Tags?.Any(t => t.Name == "inheritdoc" && t.Text.Contains("sym:cs:Lending.Store#StoreBase.Find", StringComparison.Ordinal)) == true, "MemoryStore.Find names StoreBase.Find as its doc's source");
            var save = Symbol("cs:Lending.Store#MemoryStore.Save");
            Check.True(save.Doc?.Tags?.Any(t => t.Text.Contains("sym:cs:Lending.Store#IStore.Save", StringComparison.Ordinal)) == true, "inheritdoc cref copies from IStore.Save");
        }),
        ("docs resolve cref, keep params and mark Obsolete", () =>
        {
            var borrow = Symbol("cs:Lending#Library.Borrow");
            Check.Equal("The book's catalogue number.", borrow.Doc?.Params?.GetValueOrDefault("bookId"), "the doc of the parameter bookId");
            Check.Equal("LendingException", borrow.Doc?.Throws?.FirstOrDefault()?.Type, "the exception that Borrow documents");
            Check.Equal("Borrow the book again instead.", Symbol("cs:Lending#Library.Renew").Doc?.Deprecated, "the Obsolete message of Renew");
            Check.Equal("The title, as printed on the cover.", Symbol("cs:Lending.Domain#Book.Title").Doc?.Summary, "the doc of a positional property");
        }),
        ("a route group's prefix reaches a route through a parameter", () =>
        {
            Entry("http:GET /api/books/{id:int}", "cs:Lending.Web.Routes#BookRoutes.GetBook");
            var post = Entry("http:POST /api/books/{id:int}/loans", "cs:Lending.Web.Routes#BookRoutes.MapBooks");
            Check.Equal(true, post.Inline, "the lambda of the POST route serves it inline");
        }),
        ("MapMethods gives one route per method", () =>
        {
            Entry("http:GET /ping", "cs:<global>#Health.Ping");
            Entry("http:HEAD /ping", "cs:<global>#Health.Ping");
        }),
        ("controller routes join the class route and replace the tokens", () =>
        {
            Entry("http:GET /api/Members/{id}/Loans", "cs:Lending.Web.Controllers#MembersController.LoansAsync");
            Entry("http:DELETE /admin/members/{id}", "cs:Lending.Web.Controllers#MembersController.Remove");
            Entry("http:PUT /api/Members/{id}", "cs:Lending.Web.Controllers#MembersController.Update");
            Entry("http:PATCH /api/Members/{id}", "cs:Lending.Web.Controllers#MembersController.Update");
            Check.True(!(D.EntryPoints ?? []).Any(e => e.Handler.EndsWith(".Format", StringComparison.Ordinal)), "NonAction keeps Format off the routes");
        }),
        ("a controller takes the route and the area of the nearest base that has one", () =>
        {
            Entry("http:GET /api/staff/Shelves/{id}", "cs:Lending.Web.Controllers#ShelvesController.Get");
            Entry("http:GET /branches/count", "cs:Lending.Web.Controllers#BranchesController.Count");
        }),
        ("a controller serves its base's actions, and an override keeps the base's route", () =>
        {
            Entry("http:GET /api/staff/Shelves/name", "cs:Lending.Web.Controllers#StaffController.Describe");
            Entry("http:GET /branches/name", "cs:Lending.Web.Controllers#StaffController.Describe");
            var count = Entry("http:GET /api/staff/Shelves/count", "cs:Lending.Web.Controllers#ShelvesController.Count");
            Check.Equal("src/Lending.Web/Controllers/StaffController.cs", count.RegisteredAt.Path, "the file that registers the route of Count");
            Check.True(!(D.EntryPoints ?? []).Any(e => e.Handler == "cs:Lending.Web.Controllers#StaffController.Count"), "the abstract Count serves no route");
        }),
        ("csharp-main finds Main and the top-level statements", () =>
        {
            Entry("cli:lendctl", "cs:Lending.Cli#Program.Main");
            Entry("cli:Lending.Web", "cs:<global>#Main");
        }),
        ("xUnit, NUnit and MSTest tests count as tests of the code they use", () =>
        {
            Test("cs:Lending#Library.Borrow", "Lending.Tests.LibraryTests.BorrowLendsTheBook");
            Test("cs:Lending.Store#MemoryStore.Find", "Lending.Tests.StoreTests.EmptyStoreFindsNothing");
            Test("cs:Lending.Domain#Money.operator +", "Lending.Tests.MoneyTests.AmountsAddUp");
        }),
        ("test code makes no symbols and no edges", () =>
        {
            Check.True(!D.Symbols.Any(s => s.Id.StartsWith("cs:Lending.Tests#", StringComparison.Ordinal)), "no symbol comes from the test project");
            Check.True(!D.Edges.Any(e => e.From.Contains("Lending.Tests", StringComparison.Ordinal)), "no edge starts in the test project");
        }),
        ("the notes name the packages and the Razor files that the map leaves out", () =>
        {
            var notes = string.Join("\n", D.Meta.Adapters[0].Notes ?? []);
            Check.True(notes.Contains("System.CommandLine", StringComparison.Ordinal), "the notes name the package System.CommandLine");
            Check.True(notes.Contains("1 Razor file stays", StringComparison.Ordinal), "the notes count one Razor file");
        }),
    ];

    /// <summary>Fails unless the map holds one exact edge.</summary>
    /// <param name="kind">The edge's kind.</param>
    /// <param name="from">The user's ID.</param>
    /// <param name="to">The used thing's ID.</param>
    private static void Edge(string kind, string from, string to)
    {
        var e = D.Edges.FirstOrDefault(x => x.Kind == kind && x.From == from && x.To == to);
        Check.True(e is not null, $"the map holds the {kind} edge {from} -> {to}");
        Check.Equal("exact", e!.Confidence, $"the confidence of {from} -> {to}");
    }

    /// <summary>Returns the symbol with an ID, or fails.</summary>
    /// <param name="id">The ID.</param>
    private static Symbol Symbol(string id) =>
        D.Symbols.FirstOrDefault(s => s.Id == id) ?? throw new CheckException($"the map holds the symbol {id}");

    /// <summary>Fails unless a symbol has a neutral kind and a C# word.</summary>
    /// <param name="id">The symbol's ID.</param>
    /// <param name="kind">The neutral kind.</param>
    /// <param name="languageKind">The C# word.</param>
    private static void Kind(string id, string kind, string languageKind)
    {
        var s = Symbol(id);
        Check.Equal(kind + " / " + languageKind, s.Kind + " / " + s.LanguageKind, $"the kinds of {id}");
    }

    /// <summary>Returns the entry point with an ID, after a check of its handler.</summary>
    /// <param name="id">The entry point's ID.</param>
    /// <param name="handler">The handler's ID.</param>
    private static EntryPoint Entry(string id, string handler)
    {
        var ep = (D.EntryPoints ?? []).FirstOrDefault(e => e.Id == id)
            ?? throw new CheckException($"the map holds the entry point {id}; it holds {string.Join(", ", (D.EntryPoints ?? []).Select(e => e.Id))}");
        Check.Equal(handler, ep.Handler, $"the handler of {id}");
        return ep;
    }

    /// <summary>Fails unless a test counts as a test of a symbol.</summary>
    /// <param name="id">The symbol's ID.</param>
    /// <param name="test">The test's full name.</param>
    private static void Test(string id, string test) =>
        Check.True(D.Tests?.GetValueOrDefault(id)?.Any(t => t.Name == test) == true, $"{test} counts as a test of {id}");
}
