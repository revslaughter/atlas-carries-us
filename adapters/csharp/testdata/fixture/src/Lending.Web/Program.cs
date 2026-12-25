// Starts the HTTP API: the services, the routes under /api, and the controllers.

using Lending.Store;
using Lending.Web.Routes;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton<IStore>(_ => MemoryStore.Empty());
builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddSingleton<Library>();
builder.Services.AddControllers();

var app = builder.Build();

var api = app.MapGroup("/api");
api.MapBooks();

app.MapGet("/health", () => "ok");
app.MapMethods("/ping", ["GET", "HEAD"], Health.Ping);
app.MapControllers();

app.Run();

/// <summary>Answers the probes of the load balancer.</summary>
internal static class Health
{
    /// <summary>Answers that the API runs.</summary>
    public static string Ping() => "pong";
}
