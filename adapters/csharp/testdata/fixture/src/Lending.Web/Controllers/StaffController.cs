// The base of the staff's controllers: its route, its area and its actions
// reach every controller under it.

using Microsoft.AspNetCore.Mvc;

namespace Lending.Web.Controllers;

/// <summary>Gives the staff's controllers one route and the actions that they share.</summary>
[ApiController]
[Area("staff")]
[Route("api/[area]/[controller]")]
public abstract class StaffController : ControllerBase
{
    /// <summary>Counts the things that the controller serves.</summary>
    [HttpGet("count")]
    public abstract int Count();

    /// <summary>Names the controller that answers.</summary>
    [HttpGet("name")]
    public string Describe() => GetType().Name;
}
