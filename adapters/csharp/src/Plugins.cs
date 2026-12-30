// The entry-point plugins: aspnetcore (controllers and minimal APIs) and
// csharp-main (a program's Main method or its top-level statements).

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace Acu.Adapter.CSharp;

/// <summary>Names the plugins that the adapter knows and checks a request's list.</summary>
public static class Plugins
{
    /// <summary>The plugins, sorted.</summary>
    public static readonly string[] Known = ["aspnetcore", "csharp-main"];

    /// <summary>Fails on a plugin that the adapter does not know, with a message that names the known ones.</summary>
    /// <param name="req">The request.</param>
    public static void Check(Request req)
    {
        foreach (var p in req.EntryPoints)
        {
            if (!Known.Contains(p.Plugin))
            {
                throw new UsageException($"the entry-point plugin {p.Plugin} is unknown; use {string.Join(" or ", Known)}");
            }
        }
    }
}

/// <summary>Finds entry points.</summary>
public sealed partial class Extraction
{
    /// <summary>The minimal API methods and the HTTP method that each registers; <c>MapMethods</c> takes its methods from its arguments.</summary>
    private static readonly Dictionary<string, string> MapVerbs = new(StringComparer.Ordinal)
    {
        ["MapGet"] = "GET",
        ["MapPost"] = "POST",
        ["MapPut"] = "PUT",
        ["MapDelete"] = "DELETE",
        ["MapPatch"] = "PATCH",
        ["Map"] = "ANY",
        ["MapMethods"] = "",
    };

    /// <summary>The MVC attributes that name HTTP methods.</summary>
    private static readonly Dictionary<string, string> HttpAttributes = new(StringComparer.Ordinal)
    {
        ["HttpGet"] = "GET",
        ["HttpPost"] = "POST",
        ["HttpPut"] = "PUT",
        ["HttpDelete"] = "DELETE",
        ["HttpPatch"] = "PATCH",
        ["HttpHead"] = "HEAD",
        ["HttpOptions"] = "OPTIONS",
    };

    /// <summary>The entry points found, before their IDs.</summary>
    private readonly List<EntryPoint> entryPoints = [];

    /// <summary>The <c>MapMethods</c> calls whose list of methods the adapter could not read in full.</summary>
    private int unreadMethodLists;

    /// <summary>The route calls on a builder in a field or property whose <c>MapGroup</c> prefix the adapter could not follow.</summary>
    private int lostPrefixes;

    /// <summary>The unbound <c>Map*</c> calls that make no route, because the type of their receiver is unknown and nothing shows a route builder.</summary>
    private int unprovenRoutes;

    /// <summary>Set by <see cref="Prefixes"/> when a field or property hides a prefix.</summary>
    private bool lostPrefix;

    /// <summary>The fields and properties that <see cref="Prefixes"/> follows now, to stop a circle.</summary>
    private readonly HashSet<ISymbol> heldBuilders = new(SymbolEqualityComparer.Default);

    /// <summary>The names of the members of ASP.NET Core's <c>HttpMethods</c>, each the name of its HTTP method.</summary>
    private static readonly HashSet<string> HttpMethodNames = new(StringComparer.Ordinal) { "Connect", "Delete", "Get", "Head", "Options", "Patch", "Post", "Put", "Query", "Trace" };

    /// <summary>Runs the plugins that the request names.</summary>
    private void RunPlugins()
    {
        var names = req.EntryPoints.Select(p => p.Plugin).ToHashSet(StringComparer.Ordinal);
        if (names.Contains("aspnetcore"))
        {
            foreach (var f in mapped)
            {
                MinimalApis(f);
            }
            foreach (var e in entities.Where(e => e.Symbol is INamedTypeSymbol { TypeKind: TypeKind.Class, IsAbstract: false, IsStatic: false }))
            {
                Controller(e);
            }
        }
        if (names.Contains("csharp-main"))
        {
            Programs();
        }
    }

    /// <summary>Returns the entry points with their IDs: <c>http:GET /path</c> or <c>cli:name</c>, with <c>@file:line</c> on a second one of one name; sorted by ID.</summary>
    private List<EntryPoint> FinishEntryPoints()
    {
        var taken = new HashSet<string>(StringComparer.Ordinal);
        foreach (var ep in entryPoints.OrderBy(x => x.RegisteredAt.Path, StringComparer.Ordinal).ThenBy(x => x.RegisteredAt.Line).ThenBy(x => x.Name, StringComparer.Ordinal))
        {
            var id = ep.Kind + ":" + ep.Name;
            if (!taken.Add(id))
            {
                id += "@" + ep.RegisteredAt.Path + ":" + ep.RegisteredAt.Line;
                taken.Add(id);
            }
            ep.Id = id;
        }
        return [.. entryPoints.OrderBy(x => x.Id, StringComparer.Ordinal)];
    }

    /// <summary>Finds the minimal API routes of one file: <c>MapGet</c> and its kin on a route builder of ASP.NET Core, with the prefixes of the <c>MapGroup</c> calls that lead to it.</summary>
    /// <param name="file">A mapped file.</param>
    private void MinimalApis(string file)
    {
        var model = Model(file);
        foreach (var inv in ws.Trees[file].GetRoot().DescendantNodes().OfType<InvocationExpressionSyntax>())
        {
            if (inv.Expression is not MemberAccessExpressionSyntax ma || !MapVerbs.TryGetValue(ma.Name.Identifier.ValueText, out var verb))
            {
                continue;
            }
            var args = inv.ArgumentList.Arguments;
            if (args.Count < 2)
            {
                continue;
            }
            if (Arg(args, 0, "pattern") is not { } patternArg || model.GetConstantValue(patternArg.Expression).Value is not string pattern)
            {
                continue;
            }
            if (!Framework(inv, model))
            {
                // Only a type that resolves in full, and that is no route builder, leaves no doubt.
                unprovenRoutes += Unbound(inv, model) && Doubtful(model.GetTypeInfo(ma.Expression).Type) ? 1 : 0;
                continue;
            }
            var around = Around(inv);
            var registrar = around is null ? null : Caller(inv, around);
            if (registrar is null)
            {
                continue;
            }
            var verbs = new List<string>();
            if (verb.Length > 0)
            {
                verbs.Add(verb);
            }
            else if (Arg(args, 1, "httpMethods") is { } methodsArg)
            {
                var (read, complete) = Methods(methodsArg.Expression, model);
                verbs.AddRange(read);
                unreadMethodLists += complete ? 0 : 1;
            }
            var handlerArg = Arg(args, args.Count - 1, "handler") ?? args[^1];
            var handler = HandlerOf(handlerArg.Expression, model, registrar);
            var at = new Location { Path = RepoPath(file), Line = Line(inv) };
            lostPrefix = false;
            var prefixes = Prefixes(ma.Expression, model, 0, []);
            lostPrefixes += lostPrefix ? 1 : 0;
            foreach (var prefix in prefixes.Order(StringComparer.Ordinal))
            {
                var path = JoinRoute(prefix, pattern);
                foreach (var v in verbs.Distinct(StringComparer.Ordinal))
                {
                    entryPoints.Add(new EntryPoint
                    {
                        Kind = "http",
                        Name = v + " " + path,
                        Method = v,
                        Path = path,
                        Handler = handler.Id,
                        Inline = handler.Inline ? true : null,
                        ExternalHandler = handler.External,
                        Registrar = handler.Inline ? null : registrar.Id,
                        RegisteredAt = at,
                        Plugin = "aspnetcore",
                    });
                }
            }
        }
    }

    /// <summary>Returns the HTTP methods that a <c>MapMethods</c> list names, by constant strings and members of <c>HttpMethods</c>, and whether it could read every one.</summary>
    /// <param name="list">The argument: an array, a collection expression or a collection with an initializer.</param>
    /// <param name="model">The file's semantic model.</param>
    private static (List<string> Verbs, bool Complete) Methods(ExpressionSyntax list, SemanticModel model)
    {
        IEnumerable<ExpressionSyntax?>? items = list switch
        {
            ImplicitArrayCreationExpressionSyntax a => a.Initializer.Expressions,
            ArrayCreationExpressionSyntax { Initializer: { } i } => i.Expressions,
            BaseObjectCreationExpressionSyntax { Initializer: { } i } => i.Expressions,
            CollectionExpressionSyntax c => c.Elements.Select(e => (e as ExpressionElementSyntax)?.Expression),
            _ => null,
        };
        var verbs = new List<string>();
        if (items is null)
        {
            return (verbs, false);
        }
        var complete = true;
        foreach (var item in items)
        {
            if (item is not null && model.GetConstantValue(item).Value is string text)
            {
                verbs.Add(text.ToUpperInvariant());
            }
            else if (item is MemberAccessExpressionSyntax ma && HttpMethodNames.Contains(ma.Name.Identifier.ValueText) && IsHttpMethods(ma, model))
            {
                verbs.Add(ma.Name.Identifier.ValueText.ToUpperInvariant());
            }
            else
            {
                complete = false;
            }
        }
        return (verbs, complete);
    }

    /// <summary>Reports whether a member belongs to ASP.NET Core's <c>HttpMethods</c>; without its assemblies, the class's name decides.</summary>
    /// <param name="ma">The member access.</param>
    /// <param name="model">The file's semantic model.</param>
    private static bool IsHttpMethods(MemberAccessExpressionSyntax ma, SemanticModel model) =>
        model.GetSymbolInfo(ma).Symbol is { } s
            ? s.ContainingType?.ToDisplayString() == "Microsoft.AspNetCore.Http.HttpMethods"
            : ma.Expression.ToString().Split('.', ':')[^1] == "HttpMethods";

    /// <summary>Returns an argument by its name, else by its position.</summary>
    /// <param name="args">The arguments.</param>
    /// <param name="index">The position.</param>
    /// <param name="name">The parameter's name.</param>
    private static ArgumentSyntax? Arg(SeparatedSyntaxList<ArgumentSyntax> args, int index, string name)
    {
        var named = args.FirstOrDefault(a => a.NameColon?.Name.Identifier.ValueText == name);
        if (named is not null)
        {
            return named;
        }
        return index < args.Count && args[index].NameColon is null ? args[index] : null;
    }

    /// <summary>Reports whether a call may go to ASP.NET Core's routing: Roslyn binds it, or its first candidate, to a method of <c>Microsoft.AspNetCore</c> outside the map, or finds no method at all and the receiver is a route builder.</summary>
    /// <param name="inv">The call.</param>
    /// <param name="model">The file's semantic model.</param>
    private bool Framework(InvocationExpressionSyntax inv, SemanticModel model)
    {
        if (Unbound(inv, model))
        {
            return inv.Expression is MemberAccessExpressionSyntax ma && IsRouteBuilder(ma.Expression, model, 0);
        }
        var info = model.GetSymbolInfo(inv);
        var m = (info.Symbol ?? info.CandidateSymbols.FirstOrDefault()) as IMethodSymbol;
        if (m is null)
        {
            return false;
        }
        if (Lookup(m) is not null)
        {
            return false;
        }
        var ns = (m.ReducedFrom ?? m).ContainingNamespace?.ToDisplayString() ?? "";
        return ns.StartsWith("Microsoft.AspNetCore", StringComparison.Ordinal);
    }

    /// <summary>Reports whether Roslyn finds no method, not even a candidate, for a call.</summary>
    /// <param name="inv">The call.</param>
    /// <param name="model">The file's semantic model.</param>
    private static bool Unbound(InvocationExpressionSyntax inv, SemanticModel model)
    {
        var info = model.GetSymbolInfo(inv);
        return info.Symbol is null && info.CandidateSymbols.IsEmpty;
    }

    /// <summary>Reports whether Roslyn could not tell a type.</summary>
    /// <param name="type">The type of an expression.</param>
    private static bool Unknown(ITypeSymbol? type) => type is null or { TypeKind: TypeKind.Error };

    /// <summary>Reports whether a type, a base type, an interface or a constraint of it is unresolved, so that it may be a route builder.</summary>
    /// <param name="type">The type of an expression.</param>
    private static bool Doubtful(ITypeSymbol? type) =>
        Unknown(type)
        || type!.BaseType is { } b && Doubtful(b)
        || type.AllInterfaces.Any(i => i.TypeKind == TypeKind.Error)
        || type is ITypeParameterSymbol t && t.ConstraintTypes.Any(Doubtful);

    /// <summary>Reports whether a type's name, or an interface that it implements, marks a route builder of ASP.NET Core.</summary>
    /// <param name="type">The type; an unresolved type keeps the name as written.</param>
    private static bool IsRouteBuilderType(ITypeSymbol type) =>
        type.Name is "IEndpointRouteBuilder" or "RouteGroupBuilder" or "WebApplication"
        || type.AllInterfaces.Any(i => i.Name == "IEndpointRouteBuilder")
        || type is ITypeParameterSymbol t && t.ConstraintTypes.Any(IsRouteBuilderType);

    /// <summary>Reports whether an expression is a route builder. A known type decides alone. Behind an unknown type, such as the result of a method of a package, it follows a local to its value and a call to its receiver; there a <c>WebApplicationBuilder</c> counts too, because it builds the application.</summary>
    /// <param name="expr">The receiver of a call.</param>
    /// <param name="model">Its file's semantic model.</param>
    /// <param name="depth">The depth so far, to stop a long or circular chain.</param>
    private bool IsRouteBuilder(ExpressionSyntax expr, SemanticModel model, int depth)
    {
        expr = Unwrap(expr);
        var type = model.GetTypeInfo(expr).Type;
        if (type is not null && (IsRouteBuilderType(type) || depth > 0 && type.Name == "WebApplicationBuilder"))
        {
            return true;
        }
        if (depth > 12 || !Unknown(type))
        {
            return false;
        }
        switch (expr)
        {
            case InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax ma }:
                return IsRouteBuilder(ma.Expression, model, depth + 1);
            case IdentifierNameSyntax id when model.GetSymbolInfo(id).Symbol is ILocalSymbol local:
                var init = local.DeclaringSyntaxReferences.Select(r => r.GetSyntax()).OfType<VariableDeclaratorSyntax>().FirstOrDefault()?.Initializer?.Value;
                return init is not null && IsRouteBuilder(init, Model(Workspace.RelPath(init.SyntaxTree, req.Root)), depth + 1);
            // Without ASP.NET Core's assemblies, the class that makes an application binds to nothing.
            case IdentifierNameSyntax id:
                return id.Identifier.ValueText == "WebApplication" && model.GetSymbolInfo(id).Symbol is null;
            default:
                return false;
        }
    }

    /// <summary>Describes the handler of a route.</summary>
    /// <param name="Id">The ID of the method that serves the route, or of the registering method for an inline handler.</param>
    /// <param name="Inline">True when a lambda in the registering code serves the route.</param>
    /// <param name="External">The handler's name when it lives outside the map.</param>
    private sealed record Handler(string Id, bool Inline, string? External);

    /// <summary>Finds the handler of a route: a method of the map that a method group names, else the registering method.</summary>
    /// <param name="expr">The handler argument.</param>
    /// <param name="model">The file's semantic model.</param>
    /// <param name="registrar">The method that registers the route.</param>
    private Handler HandlerOf(ExpressionSyntax expr, SemanticModel model, Entity registrar)
    {
        if (expr is LambdaExpressionSyntax or AnonymousMethodExpressionSyntax)
        {
            return new Handler(registrar.Id, true, null);
        }
        var (sym, _) = Bind(expr, model);
        if (sym is IMethodSymbol m)
        {
            if (Lookup(m) is { } e)
            {
                return new Handler(e.Id, false, null);
            }
            return new Handler(registrar.Id, false, m.ContainingType is null ? m.Name : m.ContainingType.Name + "." + m.Name);
        }
        return new Handler(registrar.Id, true, null);
    }

    /// <summary>Returns the route prefixes that a route builder carries: the patterns of the <c>MapGroup</c> calls that made it, followed through locals, fluent calls, fields, properties and the callers of a method that takes the builder as a parameter. Behind a field or property, it marks the prefix as lost where it cannot follow the value to a <c>WebApplication</c>.</summary>
    /// <param name="expr">The builder expression.</param>
    /// <param name="model">Its file's semantic model.</param>
    /// <param name="depth">The depth so far, to stop a long or circular chain.</param>
    /// <param name="seen">The methods followed so far.</param>
    private HashSet<string> Prefixes(ExpressionSyntax expr, SemanticModel model, int depth, HashSet<Entity> seen)
    {
        var none = new HashSet<string>(StringComparer.Ordinal) { "" };
        if (depth > 12)
        {
            return Unfollowed();
        }
        expr = Unwrap(expr);
        // The application itself is where every group starts, so it carries no prefix.
        if (model.GetTypeInfo(expr).Type?.Name == "WebApplication")
        {
            return none;
        }
        switch (expr)
        {
            case InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax ma } inv:
                var inner = Prefixes(ma.Expression, model, depth + 1, seen);
                // The route's own receiver is already a route builder, so an unbound MapGroup on the way to it counts.
                if (ma.Name.Identifier.ValueText == "MapGroup" && (Unbound(inv, model) || Framework(inv, model)))
                {
                    var arg = Arg(inv.ArgumentList.Arguments, 0, "prefix");
                    if (arg is null || model.GetConstantValue(arg.Expression).Value is not string prefix)
                    {
                        lostPrefix |= heldBuilders.Count > 0;
                        return inner;
                    }
                    return inner.Select(p => JoinRoute(p, prefix)).ToHashSet(StringComparer.Ordinal);
                }
                // A method of the map may add a group of its own, which the adapter does not follow.
                lostPrefix |= heldBuilders.Count > 0 && model.GetSymbolInfo(inv).Symbol is IMethodSymbol called && Lookup(called.ReducedFrom ?? called) is not null;
                return inner;
            case MemberAccessExpressionSyntax member when model.GetSymbolInfo(member).Symbol is IFieldSymbol or IPropertySymbol:
                return HeldPrefixes(model.GetSymbolInfo(member).Symbol!, depth, seen);
            case IdentifierNameSyntax id:
                var sym = model.GetSymbolInfo(id).Symbol;
                if (sym is IFieldSymbol or IPropertySymbol)
                {
                    return HeldPrefixes(sym, depth, seen);
                }
                if (sym is ILocalSymbol local)
                {
                    var init = local.DeclaringSyntaxReferences.Select(r => r.GetSyntax()).OfType<VariableDeclaratorSyntax>().FirstOrDefault()?.Initializer?.Value;
                    return init is null ? Unfollowed() : Prefixes(init, Model(Workspace.RelPath(init.SyntaxTree, req.Root)), depth + 1, seen);
                }
                if (sym is IParameterSymbol param && param.ContainingSymbol is IMethodSymbol method && Lookup(method) is { } me && seen.Add(me))
                {
                    var found = new HashSet<string>(StringComparer.Ordinal);
                    foreach (var (call, callModel) in callers.GetValueOrDefault(me) ?? [])
                    {
                        if (ArgumentFor(call, callModel, param) is { } argExpr)
                        {
                            found.UnionWith(Prefixes(argExpr, callModel, depth + 1, seen));
                        }
                    }
                    seen.Remove(me);
                    return found.Count > 0 ? found : Unfollowed();
                }
                return Unfollowed();
        }
        return Unfollowed();

        // No prefix is known here; behind a field or property, one may be lost.
        HashSet<string> Unfollowed()
        {
            lostPrefix |= heldBuilders.Count > 0;
            return none;
        }
    }

    /// <summary>Returns the prefixes of a route builder that a field or property of the map holds. It reads the initializer, the expression body and the assignments in the declaring type; when they give no single answer, it returns no prefix and marks the prefix as lost.</summary>
    /// <param name="member">The field or property.</param>
    /// <param name="depth">The depth so far.</param>
    /// <param name="seen">The methods followed so far.</param>
    private HashSet<string> HeldPrefixes(ISymbol member, int depth, HashSet<Entity> seen)
    {
        var none = new HashSet<string>(StringComparer.Ordinal) { "" };
        var held = member.OriginalDefinition;
        // A member of outside code carries no prefix that the map could show.
        if (held.DeclaringSyntaxReferences.Length == 0 || !heldBuilders.Add(held))
        {
            return none;
        }
        var values = new List<ExpressionSyntax>();
        foreach (var decl in held.DeclaringSyntaxReferences.Select(r => r.GetSyntax()))
        {
            var value = decl switch
            {
                VariableDeclaratorSyntax v => v.Initializer?.Value,
                PropertyDeclarationSyntax p => p.Initializer?.Value ?? p.ExpressionBody?.Expression,
                _ => null,
            };
            if (value is not null)
            {
                values.Add(value);
            }
        }
        foreach (var type in held.ContainingType.DeclaringSyntaxReferences.Select(r => r.GetSyntax()))
        {
            var typeModel = Model(Workspace.RelPath(type.SyntaxTree, req.Root));
            values.AddRange(type.DescendantNodes().OfType<AssignmentExpressionSyntax>()
                .Where(a => SymbolEqualityComparer.Default.Equals(typeModel.GetSymbolInfo(a.Left).Symbol?.OriginalDefinition, held))
                .Select(a => a.Right));
        }
        // A null or default value only stands in until the real builder arrives.
        var found = values
            .Where(v => !StandsIn(v))
            .Select(v => Prefixes(v, Model(Workspace.RelPath(v.SyntaxTree, req.Root)), depth + 1, seen))
            .ToList();
        heldBuilders.Remove(held);
        if (found.Count > 0 && found.All(f => f.SetEquals(found[0])))
        {
            return found[0];
        }
        lostPrefix = true;
        return none;
    }

    /// <summary>Returns an expression without the parentheses and the <c>!</c> operators around it.</summary>
    /// <param name="expr">The expression.</param>
    private static ExpressionSyntax Unwrap(ExpressionSyntax expr)
    {
        while (expr is ParenthesizedExpressionSyntax or PostfixUnaryExpressionSyntax { RawKind: (int)SyntaxKind.SuppressNullableWarningExpression })
        {
            expr = expr is ParenthesizedExpressionSyntax par ? par.Expression : ((PostfixUnaryExpressionSyntax)expr).Operand;
        }
        return expr;
    }

    /// <summary>Reports whether a value is itself <c>null</c> or <c>default</c>, so that it holds no builder.</summary>
    /// <param name="value">The value of a field or property.</param>
    private static bool StandsIn(ExpressionSyntax value) =>
        Unwrap(value) is DefaultExpressionSyntax or LiteralExpressionSyntax { RawKind: (int)SyntaxKind.NullLiteralExpression or (int)SyntaxKind.DefaultLiteralExpression };

    /// <summary>Returns the expression that a call passes for a parameter; for an extension method, the receiver passes the first.</summary>
    /// <param name="call">The call.</param>
    /// <param name="model">The call's semantic model.</param>
    /// <param name="param">The parameter.</param>
    private static ExpressionSyntax? ArgumentFor(InvocationExpressionSyntax call, SemanticModel model, IParameterSymbol param)
    {
        if (model.GetOperation(call) is Microsoft.CodeAnalysis.Operations.IInvocationOperation op)
        {
            var arg = op.Arguments.FirstOrDefault(a => a.Parameter?.Ordinal == param.Ordinal);
            switch (arg?.Value.Syntax)
            {
                case ArgumentSyntax a2:
                    return a2.Expression;
                case ExpressionSyntax e:
                    return e;
            }
        }
        var method = (IMethodSymbol)param.ContainingSymbol;
        var index = param.Ordinal;
        if (method.IsExtensionMethod && call.Expression is MemberAccessExpressionSyntax ma)
        {
            if (index == 0)
            {
                return ma.Expression;
            }
            index--;
        }
        var args = call.ArgumentList.Arguments;
        return args.FirstOrDefault(a => a.NameColon?.Name.Identifier.ValueText == param.Name)?.Expression
            ?? (index < args.Count && args[index].NameColon is null ? args[index].Expression : null);
    }

    /// <summary>Joins a route prefix and a pattern as ASP.NET Core does: one slash between them, and a slash in front.</summary>
    /// <param name="prefix">The prefix, perhaps empty.</param>
    /// <param name="pattern">The pattern, as written.</param>
    public static string JoinRoute(string prefix, string pattern)
    {
        if (prefix.Length == 0)
        {
            return pattern.StartsWith('/') ? pattern : "/" + pattern;
        }
        return prefix.TrimEnd('/') + "/" + pattern.TrimStart('/');
    }

    /// <summary>Finds the routes of a controller: each public action with an HTTP or route attribute, under the controller's route. As MVC does, it takes the route and the area from the nearest class of the base chain that has one, and serves the actions of its bases too.</summary>
    /// <param name="e">A class's entity.</param>
    private void Controller(Entity e)
    {
        var t = (INamedTypeSymbol)e.Symbol;
        if (!IsController(t))
        {
            return;
        }
        var chain = Chain(t, c => c.BaseType).ToList();
        var classRoutes = Templates(Nearest(chain, n => n == "Route"), "Route");
        var area = Templates(Nearest(chain, n => n == "Area"), "Area").FirstOrDefault();
        var controller = t.Name.EndsWith("Controller", StringComparison.Ordinal) ? t.Name[..^"Controller".Length] : t.Name;
        var overridden = new HashSet<ISymbol>(SymbolEqualityComparer.Default);
        foreach (var m in chain.SelectMany(c => c.GetMembers()).OfType<IMethodSymbol>().Where(m => m is { MethodKind: MethodKind.Ordinary, DeclaredAccessibility: Accessibility.Public, IsStatic: false }))
        {
            // The chain starts at the controller, so an override comes before the method that it replaces.
            if (m.OverriddenMethod is { } replaced)
            {
                overridden.Add(replaced);
            }
            var versions = Chain(m, x => x.OverriddenMethod).ToList();
            if (overridden.Contains(m) || Lookup(m) is not { } me || Nearest(versions, n => n == "NonAction").Count > 0)
            {
                continue;
            }
            var attrs = Nearest(versions, n => n is "Route" or "AcceptVerbs" || HttpAttributes.ContainsKey(n));
            var routes = new List<(string Verb, string? Template, SyntaxNode? At)>();
            var methodRoutes = Templates(attrs, "Route");
            foreach (var a in attrs)
            {
                var name = AttrName(a);
                if (HttpAttributes.TryGetValue(name, out var verb))
                {
                    var tmpl = a.ConstructorArguments.FirstOrDefault().Value as string;
                    if (tmpl is not null)
                    {
                        routes.Add((verb, tmpl, a.ApplicationSyntaxReference?.GetSyntax()));
                    }
                    else if (methodRoutes.Count > 0)
                    {
                        routes.AddRange(methodRoutes.Select(r => (verb, (string?)r, a.ApplicationSyntaxReference?.GetSyntax())));
                    }
                    else
                    {
                        routes.Add((verb, null, a.ApplicationSyntaxReference?.GetSyntax()));
                    }
                }
                else if (name == "AcceptVerbs")
                {
                    var verbs = a.ConstructorArguments.SelectMany(c => c.Kind == TypedConstantKind.Array ? c.Values : [c]).Select(v => v.Value as string).OfType<string>();
                    var tmpl = a.NamedArguments.FirstOrDefault(n => n.Key == "Route").Value.Value as string;
                    foreach (var v in verbs)
                    {
                        routes.Add((v.ToUpperInvariant(), tmpl, a.ApplicationSyntaxReference?.GetSyntax()));
                    }
                }
            }
            if (routes.Count == 0)
            {
                var routeAttr = attrs.FirstOrDefault(a => AttrName(a) == "Route")?.ApplicationSyntaxReference?.GetSyntax();
                if (methodRoutes.Count > 0)
                {
                    routes.AddRange(methodRoutes.Select(r => ("ANY", (string?)r, routeAttr)));
                }
                else if (classRoutes.Count > 0)
                {
                    routes.Add(("ANY", null, null));
                }
            }
            foreach (var (verb, tmpl, at) in routes)
            {
                var bases = tmpl is not null && (tmpl.StartsWith('/') || tmpl.StartsWith("~/", StringComparison.Ordinal)) || classRoutes.Count == 0 ? [""] : classRoutes;
                foreach (var b in bases)
                {
                    var template = tmpl is null ? b : tmpl.StartsWith("~/", StringComparison.Ordinal) ? tmpl[1..] : JoinRoute(b, tmpl);
                    var path = ReplaceTokens(JoinRoute("", template), controller, m.Name, area);
                    var where = at ?? me.Decl;
                    var registered = new Location { Path = RepoPath(FileOf(where)), Line = Line(where) };
                    if (entryPoints.Any(x => x.Handler == me.Id && x.Name == verb + " " + path && x.RegisteredAt.Path == registered.Path && x.RegisteredAt.Line == registered.Line))
                    {
                        // Another controller under the same base serves this action on the same route.
                        continue;
                    }
                    entryPoints.Add(new EntryPoint
                    {
                        Kind = "http",
                        Name = verb + " " + path,
                        Method = verb,
                        Path = path,
                        Handler = me.Id,
                        RegisteredAt = registered,
                        Plugin = "aspnetcore",
                    });
                }
            }
        }
    }

    /// <summary>Reports whether a class is an MVC controller: it or a base carries <c>[ApiController]</c> or <c>[Controller]</c>, a base is named <c>Controller</c> or <c>ControllerBase</c>, or its own name ends with <c>Controller</c>; and no <c>[NonController]</c>.</summary>
    /// <param name="t">The class.</param>
    private static bool IsController(INamedTypeSymbol t)
    {
        if (t.GetAttributes().Any(a => AttrName(a) == "NonController") || t.DeclaredAccessibility != Accessibility.Public)
        {
            return false;
        }
        for (var c = t; c is not null; c = c.BaseType)
        {
            if (c.GetAttributes().Any(a => AttrName(a) is "ApiController" or "Controller"))
            {
                return true;
            }
            if (!SymbolEqualityComparer.Default.Equals(c, t) && c.Name is "Controller" or "ControllerBase")
            {
                return true;
            }
        }
        return t.Name.EndsWith("Controller", StringComparison.Ordinal);
    }

    /// <summary>Returns a symbol, the symbol behind it, and so on to the end: a class and its bases, or a method and those it overrides.</summary>
    /// <typeparam name="T">The kind of symbol.</typeparam>
    /// <param name="first">The symbol to start at.</param>
    /// <param name="next">Returns the next symbol, or null at the end.</param>
    private static IEnumerable<T> Chain<T>(T first, Func<T, T?> next) where T : class, ISymbol
    {
        for (var s = first; s is not null; s = next(s))
        {
            yield return s;
        }
    }

    /// <summary>Returns the attributes with a wanted name of the nearest symbol that has one, or none.</summary>
    /// <param name="chain">The symbols, nearest first.</param>
    /// <param name="wanted">Reports whether a name, without <c>Attribute</c>, is wanted.</param>
    private static List<AttributeData> Nearest(IEnumerable<ISymbol> chain, Func<string, bool> wanted) =>
        chain.Select(s => s.GetAttributes().Where(a => wanted(AttrName(a))).ToList()).FirstOrDefault(l => l.Count > 0) ?? [];

    /// <summary>Returns the templates of the attributes of one name.</summary>
    /// <param name="attrs">The attributes.</param>
    /// <param name="name">The attribute's name, without <c>Attribute</c>.</param>
    private static List<string> Templates(IEnumerable<AttributeData> attrs, string name) =>
        attrs.Where(a => AttrName(a) == name).Select(a => a.ConstructorArguments.FirstOrDefault().Value as string).OfType<string>().ToList();

    /// <summary>Returns an attribute's class name without <c>Attribute</c>; an unresolved attribute gives the name as written.</summary>
    /// <param name="a">The attribute.</param>
    private static string AttrName(AttributeData a)
    {
        var name = a.AttributeClass?.Name ?? "";
        return name.EndsWith("Attribute", StringComparison.Ordinal) ? name[..^"Attribute".Length] : name;
    }

    /// <summary>Replaces the route tokens <c>[controller]</c>, <c>[action]</c> and <c>[area]</c>, as MVC does; an action loses the suffix <c>Async</c>.</summary>
    /// <param name="path">The route.</param>
    /// <param name="controller">The controller's name without <c>Controller</c>.</param>
    /// <param name="action">The method's name.</param>
    /// <param name="area">The area, if any.</param>
    private static string ReplaceTokens(string path, string controller, string action, string? area)
    {
        if (action.EndsWith("Async", StringComparison.Ordinal) && action.Length > 5)
        {
            action = action[..^5];
        }
        path = path.Replace("[controller]", controller, StringComparison.OrdinalIgnoreCase)
            .Replace("[action]", action, StringComparison.OrdinalIgnoreCase);
        if (area is not null)
        {
            path = path.Replace("[area]", area, StringComparison.OrdinalIgnoreCase);
        }
        return path;
    }

    /// <summary>Finds each program: the top-level statements of a project, else a static <c>Main</c> method of a project that builds a program.</summary>
    private void Programs()
    {
        foreach (var group in entities.GroupBy(e => e.Project))
        {
            var p = group.Key;
            var tls = group.FirstOrDefault(e => e.LanguageKind == "top-level statements");
            var mains = tls is not null
                ? [tls]
                : group.Where(e => p.IsExe && e.Symbol is IMethodSymbol { Name: "Main", IsStatic: true, MethodKind: MethodKind.Ordinary }).ToList();
            foreach (var m in mains)
            {
                entryPoints.Add(new EntryPoint
                {
                    Kind = "cli",
                    Name = p.Name,
                    Handler = m.Id,
                    RegisteredAt = new Location { Path = RepoPath(m.File), Line = Line(m.Decl) },
                    Plugin = "csharp-main",
                });
            }
        }
    }
}
