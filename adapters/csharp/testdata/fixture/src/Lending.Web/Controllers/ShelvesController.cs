// Two controllers under StaffController: one takes the base's route, and one
// sets its own.

using Microsoft.AspNetCore.Mvc;

namespace Lending.Web.Controllers;

/// <summary>Serves the shelves, under the route of its base.</summary>
public class ShelvesController : StaffController
{
    /// <summary>Counts the shelves; the base's attribute gives the route.</summary>
    public override int Count() => 12;

    /// <summary>Returns the label of one shelf.</summary>
    /// <param name="id">The shelf's number.</param>
    [HttpGet("{id}")]
    public string Get(int id) => "Shelf " + id;
}

/// <summary>Serves the branches, under a route of its own.</summary>
[Route("branches")]
public class BranchesController : StaffController
{
    /// <summary>Counts the branches.</summary>
    public override int Count() => 3;
}
