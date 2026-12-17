// Walks the code of every file once and records what it uses: calls from
// each callable, imports between units, the symbols that each test uses, and
// the edges that declarations make (types, bases and overrides).

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Operations;

namespace Acu.Adapter.CSharp;

/// <summary>Records uses.</summary>
public sealed partial class Extraction
{
    /// <summary>The test frameworks' attributes that mark a test method: xUnit, NUnit and MSTest.</summary>
    private static readonly HashSet<string> TestAttributes = new(StringComparer.Ordinal)
    {
        "Fact", "Theory", "Test", "TestCase", "TestCaseSource", "TestMethod", "DataTestMethod",
    };

    /// <summary>The edges, by their user, kind and target.</summary>
    private readonly Dictionary<(string From, string Kind, string To), Edge> edges = [];

    /// <summary>The tests that use each symbol, by the symbol's ID.</summary>
    private readonly Dictionary<string, Dictionary<string, TestUse>> tests = new(StringComparer.Ordinal);

    /// <summary>The call sites of each method of the project, for the plugins that follow a parameter back to its callers.</summary>
    private readonly Dictionary<Entity, List<(InvocationExpressionSyntax Call, SemanticModel Model)>> callers = [];

    /// <summary>Counts of call sites inside callables: to the map, to outside code, to one candidate, and to nothing.</summary>
    private int callsMapped, callsOutside, callsCandidate, callsUnresolved;

    /// <summary>The outside namespaces that each unit's files name in <c>using</c> directives.</summary>
    private readonly Dictionary<string, SortedSet<string>> externalImports = new(StringComparer.Ordinal);

    /// <summary>Walks every mapped file and every test file.</summary>
    private void WalkAll()
    {
        foreach (var f in mapped)
        {
            WalkFile(f, test: false);
        }
        foreach (var f in testFiles)
        {
            WalkFile(f, test: true);
        }
    }

    /// <summary>Adds an edge, or counts one more use of it; the line keeps the first use.</summary>
    /// <param name="from">The user's ID.</param>
    /// <param name="kind">The kind of use.</param>
    /// <param name="to">The used thing's ID.</param>
    /// <param name="line">The line of the use, or null.</param>
    /// <param name="heuristic">True when the adapter picked the target from candidates.</param>
    private void AddEdge(string from, string kind, string to, int? line, bool heuristic = false)
    {
        if (edges.TryGetValue((from, kind, to), out var e))
        {
            e.Count = (e.Count ?? 1) + 1;
            if (line is not null && (e.Line is null || line < e.Line))
            {
                e.Line = line;
            }
            if (!heuristic)
            {
                e.Confidence = "exact";
            }
            return;
        }
        edges[(from, kind, to)] = new Edge { From = from, To = to, Kind = kind, Confidence = heuristic ? "heuristic" : "exact", Line = line };
    }

    /// <summary>Walks one file: each name and each construct that calls code, with the callable, unit and test around it.</summary>
    /// <param name="file">The file, relative to the root.</param>
    /// <param name="test">True for a test file, whose code records tests only.</param>
    private void WalkFile(string file, bool test)
    {
        var model = Model(file);
        var root = ws.Trees[file].GetRoot();
        if (!test)
        {
            ExternalUsings(file, (CompilationUnitSyntax)root);
        }
        var testMethods = test ? TestMethodsOf(root, model) : [];
        foreach (var node in root.DescendantNodes())
        {
            switch (node)
            {
                case SimpleNameSyntax name when !InNameof(name) && name.Parent is not UsingDirectiveSyntax and not QualifiedNameSyntax { Parent: UsingDirectiveSyntax or NamespaceDeclarationSyntax or FileScopedNamespaceDeclarationSyntax } and not NamespaceDeclarationSyntax and not FileScopedNamespaceDeclarationSyntax:
                    Use(name, model, file, test, testMethods);
                    break;
                case BaseObjectCreationExpressionSyntax or ConstructorInitializerSyntax or PrimaryConstructorBaseTypeSyntax or ElementAccessExpressionSyntax
                    or BinaryExpressionSyntax or PrefixUnaryExpressionSyntax or PostfixUnaryExpressionSyntax or CastExpressionSyntax or AssignmentExpressionSyntax:
                    Use(node, model, file, test, testMethods);
                    break;
            }
            if (node is InvocationExpressionSyntax inv && !test)
            {
                CountCall(inv, model);
            }
            else if (node is BaseObjectCreationExpressionSyntax creation && !test)
            {
                CountCall(creation, model);
            }
        }
    }

    /// <summary>Records the outside namespaces that a file's <c>using</c> directives name, for its unit's <c>externalImports</c>.</summary>
    /// <param name="file">The file.</param>
    /// <param name="root">Its syntax root.</param>
    private void ExternalUsings(string file, CompilationUnitSyntax root)
    {
        if (!fileUnit.TryGetValue(file, out var unit))
        {
            return;
        }
        foreach (var u in root.DescendantNodes().OfType<UsingDirectiveSyntax>())
        {
            if (u.NamespaceOrType is null)
            {
                continue;
            }
            var name = u.NamespaceOrType.ToString().Replace("global::", "");
            if (ProjectNamespace(name))
            {
                continue;
            }
            if (!externalImports.TryGetValue(unit, out var set))
            {
                externalImports[unit] = set = new SortedSet<string>(StringComparer.Ordinal);
            }
            set.Add(name);
        }
    }

    /// <summary>Reports whether a name is a namespace of the map, or a namespace above one, or a type in one.</summary>
    /// <param name="name">A dotted name.</param>
    private bool ProjectNamespace(string name)
    {
        namespaces ??= entities.Where(e => e.Owner is null && e.Namespace != "<global>").Select(e => e.Namespace).ToHashSet(StringComparer.Ordinal);
        return namespaces.Any(ns => ns == name || ns.StartsWith(name + ".", StringComparison.Ordinal) || name.StartsWith(ns + ".", StringComparison.Ordinal));
    }

    /// <summary>The namespaces that the map's types sit in, once known.</summary>
    private HashSet<string>? namespaces;

    /// <summary>Finds the test methods of a file: methods with an xUnit, NUnit or MSTest attribute, by name, so the frameworks need not be present.</summary>
    /// <param name="root">The file's syntax root.</param>
    /// <param name="model">The file's semantic model.</param>
    private Dictionary<MethodDeclarationSyntax, TestUse> TestMethodsOf(SyntaxNode root, SemanticModel model)
    {
        var found = new Dictionary<MethodDeclarationSyntax, TestUse>();
        foreach (var m in root.DescendantNodes().OfType<MethodDeclarationSyntax>())
        {
            var isTest = m.AttributeLists.SelectMany(a => a.Attributes).Any(a =>
            {
                var n = a.Name switch
                {
                    QualifiedNameSyntax q => q.Right.Identifier.ValueText,
                    AliasQualifiedNameSyntax aq => aq.Name.Identifier.ValueText,
                    SimpleNameSyntax s => s.Identifier.ValueText,
                    _ => a.Name.ToString(),
                };
                if (n.EndsWith("Attribute", StringComparison.Ordinal))
                {
                    n = n[..^"Attribute".Length];
                }
                return TestAttributes.Contains(n);
            });
            if (!isTest || model.GetDeclaredSymbol(m) is not { } sym)
            {
                continue;
            }
            var type = sym.ContainingType.ToDisplayString(SymbolDisplayFormat.FullyQualifiedFormat).Replace("global::", "");
            found[m] = new TestUse
            {
                Name = type + "." + sym.Name,
                Location = new Location { Path = RepoPath(Workspace.RelPath(m.SyntaxTree, req.Root)), Line = Line(m) },
            };
        }
        return found;
    }

    /// <summary>Reports whether a name sits inside <c>nameof(…)</c>, which names code without using it.</summary>
    /// <param name="node">A name.</param>
    private static bool InNameof(SyntaxNode node)
    {
        foreach (var a in node.Ancestors())
        {
            if (a is InvocationExpressionSyntax { Expression: IdentifierNameSyntax { Identifier.ValueText: "nameof" } })
            {
                return true;
            }
            if (a is StatementSyntax or MemberDeclarationSyntax)
            {
                return false;
            }
        }
        return false;
    }

    /// <summary>Records what one node uses: an import between units, a call from the callable around it, and a use by the test around it.</summary>
    /// <param name="node">A name, or a construct that calls code.</param>
    /// <param name="model">The file's semantic model.</param>
    /// <param name="file">The file.</param>
    /// <param name="test">True in a test file.</param>
    /// <param name="testMethods">The test methods of the file.</param>
    private void Use(SyntaxNode node, SemanticModel model, string file, bool test, Dictionary<MethodDeclarationSyntax, TestUse> testMethods)
    {
        var (target, heuristic) = Bind(node, model);
        var e = Lookup(target);
        if (e is null || target is null)
        {
            return;
        }
        if (test)
        {
            if (node.FirstAncestorOrSelf<MethodDeclarationSyntax>() is { } m && testMethods.TryGetValue(m, out var t))
            {
                if (!tests.TryGetValue(e.Id, out var list))
                {
                    tests[e.Id] = list = new Dictionary<string, TestUse>(StringComparer.Ordinal);
                }
                list.TryAdd(t.Name, t);
            }
            return;
        }
        var around = Around(node);
        var fromUnit = around?.Unit ?? (fileUnit.TryGetValue(file, out var fu) ? fu : null);
        if (fromUnit is not null && fromUnit != e.Unit)
        {
            AddEdge(fromUnit, "imports", e.Unit, null);
        }
        if (!e.Callable || !CallsInto(target))
        {
            return;
        }
        InvocationExpressionSyntax? call = node.Parent switch
        {
            MemberAccessExpressionSyntax ma when ma.Name == node && ma.Parent is InvocationExpressionSyntax i && i.Expression == ma => i,
            InvocationExpressionSyntax i when i.Expression == node => i,
            _ => null,
        };
        if (call is not null)
        {
            if (!callers.TryGetValue(e, out var sites))
            {
                callers[e] = sites = [];
            }
            sites.Add((call, model));
        }
        if (Caller(node, around) is { } caller)
        {
            AddEdge(caller.Id, "calls", e.Id, Line(node), heuristic);
        }
    }

    /// <summary>Binds a node to a symbol: Roslyn's answer, the method that a method group names, or the one candidate of a failed resolution. The flag says the adapter picked the target from a failed resolution.</summary>
    /// <param name="node">A node.</param>
    /// <param name="model">The file's semantic model.</param>
    private static (ISymbol? Symbol, bool Heuristic) Bind(SyntaxNode node, SemanticModel model)
    {
        var info = model.GetSymbolInfo(node);
        if (info.Symbol is { } s)
        {
            return (s, false);
        }
        // A method group passed as a Delegate, such as a route's handler,
        // fails overload resolution in the symbol info, but the operation
        // tree names the one method that the delegate runs.
        var group = node.Parent is MemberAccessExpressionSyntax ma && ma.Name == node ? ma : node;
        if (model.GetOperation(group) is IMethodReferenceOperation reference)
        {
            return (reference.Method, false);
        }
        if (info.CandidateSymbols.Length == 1)
        {
            return (info.CandidateSymbols[0], info.CandidateReason != CandidateReason.Inaccessible);
        }
        return (null, false);
    }

    /// <summary>Reports whether a use runs code: a method, constructor, operator or accessor; not a type name, a field or a local function.</summary>
    /// <param name="target">The symbol that a use binds to.</param>
    private static bool CallsInto(ISymbol target) => target switch
    {
        IMethodSymbol m => m.MethodKind is not MethodKind.LocalFunction and not MethodKind.AnonymousFunction,
        IPropertySymbol => true,
        IEventSymbol => false,
        _ => false,
    };

    /// <summary>Returns the entity of the nearest declaration around a node: a member, a type or the top-level statements.</summary>
    /// <param name="node">A node.</param>
    private Entity? Around(SyntaxNode node)
    {
        for (var a = node.Parent; a is not null; a = a.Parent)
        {
            if (byDecl.TryGetValue(a, out var e))
            {
                return e;
            }
        }
        return null;
    }

    /// <summary>Returns the callable whose code holds a node, or null for code that runs in no callable: a field's initializer, an attribute or a default value.</summary>
    /// <param name="node">A node.</param>
    /// <param name="around">The entity of the nearest declaration.</param>
    private Entity? Caller(SyntaxNode node, Entity? around)
    {
        if (around is null)
        {
            return null;
        }
        for (var a = node.Parent; a is not null && !byDecl.ContainsKey(a); a = a.Parent)
        {
            if (a is AttributeSyntax or ParameterSyntax)
            {
                return null;
            }
            if (a is PrimaryConstructorBaseTypeSyntax && around.Symbol is INamedTypeSymbol)
            {
                return entities.FirstOrDefault(x => x.Owner == around && x.LanguageKind == "primary constructor");
            }
        }
        if (around.Decl is PropertyDeclarationSyntax { Initializer: { } init } && init.Span.Contains(node.Span))
        {
            return null;
        }
        return around.Callable ? around : null;
    }

    /// <summary>Counts one call site inside a callable for the notes: to the map, to outside code, to one candidate, or to nothing.</summary>
    /// <param name="call">An invocation or object creation.</param>
    /// <param name="model">The file's semantic model.</param>
    private void CountCall(ExpressionSyntax call, SemanticModel model)
    {
        if (Caller(call, Around(call)) is null)
        {
            return;
        }
        if (call is InvocationExpressionSyntax { Expression: IdentifierNameSyntax { Identifier.ValueText: "nameof" } })
        {
            return;
        }
        var info = model.GetSymbolInfo(call);
        if (info.Symbol is { } s)
        {
            if (Lookup(s) is not null)
            {
                callsMapped++;
            }
            else
            {
                callsOutside++;
            }
        }
        else if (info.CandidateSymbols.Length == 1)
        {
            callsCandidate++;
        }
        else
        {
            callsUnresolved++;
        }
    }

    /// <summary>Adds the edges that declarations make: types of fields, parameters and results; bases; interfaces; and overrides.</summary>
    private void DeclarationEdges()
    {
        foreach (var e in entities)
        {
            var line = Line(e.Decl);
            switch (e.Symbol)
            {
                case INamedTypeSymbol t:
                    if (t.TypeKind == TypeKind.Interface)
                    {
                        foreach (var i in t.Interfaces)
                        {
                            if (Lookup(i) is { } ie)
                            {
                                AddEdge(e.Id, "extends", ie.Id, line);
                            }
                        }
                        break;
                    }
                    if (t.BaseType is { } b && Lookup(b) is { } be)
                    {
                        AddEdge(e.Id, "extends", be.Id, line);
                    }
                    foreach (var i in t.Interfaces)
                    {
                        if (Lookup(i) is { } ie)
                        {
                            AddEdge(e.Id, "implements", ie.Id, line);
                        }
                    }
                    if (t.DelegateInvokeMethod is { } invoke)
                    {
                        CallableTypeEdges(e, invoke.Parameters, invoke.ReturnsVoid ? null : invoke.ReturnType, line);
                    }
                    break;
                case IMethodSymbol m when e.LanguageKind != "top-level statements":
                    CallableTypeEdges(e, m.Parameters, m.ReturnsVoid || m.MethodKind is MethodKind.Constructor or MethodKind.StaticConstructor ? null : m.ReturnType, line);
                    if (m.OverriddenMethod is { } om && Lookup(om) is { } ome)
                    {
                        AddEdge(e.Id, "overrides", ome.Id, line);
                    }
                    break;
                case IPropertySymbol p:
                    if (p.IsIndexer)
                    {
                        CallableTypeEdges(e, p.Parameters, p.Type, line);
                    }
                    else
                    {
                        TypeEdges(e, p.Type, "field_type", line);
                    }
                    if (p.OverriddenProperty is { } op && Lookup(op) is { } ope)
                    {
                        AddEdge(e.Id, "overrides", ope.Id, line);
                    }
                    break;
                case IFieldSymbol f when f.ContainingType.TypeKind != TypeKind.Enum:
                    TypeEdges(e, f.Type, "field_type", line);
                    break;
                case IEventSymbol ev:
                    TypeEdges(e, ev.Type, "field_type", line);
                    if (ev.OverriddenEvent is { } oe && Lookup(oe) is { } oee)
                    {
                        AddEdge(e.Id, "overrides", oee.Id, line);
                    }
                    break;
            }
        }
    }

    /// <summary>Adds the <c>param_type</c> and <c>return_type</c> edges of a callable.</summary>
    /// <param name="e">The callable's entity.</param>
    /// <param name="parameters">Its parameters.</param>
    /// <param name="result">Its result type, or null.</param>
    /// <param name="line">The declaration's line.</param>
    private void CallableTypeEdges(Entity e, IEnumerable<IParameterSymbol> parameters, ITypeSymbol? result, int line)
    {
        foreach (var p in parameters)
        {
            TypeEdges(e, p.Type, "param_type", line);
        }
        if (result is not null)
        {
            TypeEdges(e, result, "return_type", line);
        }
    }

    /// <summary>Adds one edge of a kind to each of the project's types that a type names.</summary>
    /// <param name="e">The user.</param>
    /// <param name="t">The type.</param>
    /// <param name="kind">The edge's kind.</param>
    /// <param name="line">The declaration's line.</param>
    private void TypeEdges(Entity e, ITypeSymbol t, string kind, int line)
    {
        var refs = new SortedSet<string>(StringComparer.Ordinal);
        TypeRefs(t, refs, 0);
        foreach (var r in refs)
        {
            if (r != e.Id && !edges.ContainsKey((e.Id, kind, r)))
            {
                AddEdge(e.Id, kind, r, line);
            }
        }
    }
}
