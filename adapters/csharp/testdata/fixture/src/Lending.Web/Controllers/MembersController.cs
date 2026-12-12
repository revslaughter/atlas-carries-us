// The member routes, as an MVC controller with attribute routes.

using Microsoft.AspNetCore.Mvc;

namespace Lending.Web.Controllers;

/// <summary>Lists members and their loans.</summary>
/// <param name="library">The library.</param>
[ApiController]
[Route("api/[controller]")]
public class MembersController(Library library) : ControllerBase
{
    /// <summary>Lists the members who hold a loan.</summary>
    [HttpGet]
    public IEnumerable<Member> List() => library.OpenLoans.Select(l => l.Member).Distinct();

    /// <summary>Counts the open loans of one member.</summary>
    /// <param name="id">The member's number.</param>
    [HttpGet("{id}")]
    public int Get(int id) => library.CountOpen(new MemberId(id));

    /// <summary>Changes a member's name.</summary>
    /// <param name="id">The member's number.</param>
    /// <param name="member">The new data.</param>
    [AcceptVerbs("PUT", "PATCH", Route = "{id}")]
    public IActionResult Update(int id, Member member) => id == member.Id.Value ? NoContent() : BadRequest();

    /// <summary>Removes a member; the route starts at the root.</summary>
    /// <param name="id">The member's number.</param>
    [HttpDelete("/admin/members/{id}")]
    public IActionResult Remove(int id) => NoContent();

    /// <summary>Lists the loans of a member.</summary>
    /// <param name="id">The member's number.</param>
    [HttpGet("{id}/[action]")]
    public Task<IEnumerable<Loan>> LoansAsync(int id) =>
        Task.FromResult(library.OpenLoans.Where(l => l.Member.Id.Value == id));

    /// <summary>Formats a name; MVC never routes to it.</summary>
    /// <param name="name">The name.</param>
    [NonAction]
    public string Format(string name) => name.Trim();
}
