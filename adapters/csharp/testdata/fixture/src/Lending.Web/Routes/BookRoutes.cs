// The book routes: a route group under the prefix that the caller gives.

using Microsoft.AspNetCore.Http.HttpResults;

namespace Lending.Web.Routes;

/// <summary>Maps the routes that list, show and lend books.</summary>
public static class BookRoutes
{
    /// <summary>Adds the book routes under <c>/books</c> to a route builder.</summary>
    /// <param name="routes">The builder; <c>Program</c> passes the <c>/api</c> group.</param>
    /// <returns>The group of book routes.</returns>
    public static RouteGroupBuilder MapBooks(this IEndpointRouteBuilder routes)
    {
        var group = routes.MapGroup("/books").WithTags("Books");

        group.MapGet("/", (Library library) => library.Store.All);
        group.MapGet("/{id:int}", GetBook);
        group.MapPost("/{id:int}/loans", (Library library, int id, int member) =>
            library.Borrow(new BookId(id), new MemberId(member)));

        return group;
    }

    /// <summary>Returns one book, or 404.</summary>
    /// <param name="id">The catalogue number.</param>
    /// <param name="library">The library.</param>
    public static Results<Ok<Book>, NotFound> GetBook(int id, Library library) =>
        library.Store.Find(new BookId(id)) is { } book ? TypedResults.Ok(book) : TypedResults.NotFound();
}
