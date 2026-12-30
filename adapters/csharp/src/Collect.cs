// Finds every declaration in the files that the map shows, and gives each
// declared thing one entity, one ID and its kind.

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace Acu.Adapter.CSharp;

/// <summary>Runs one extraction: declarations, containers, symbols, edges, tests and entry points.</summary>
public sealed partial class Extraction
{
    /// <summary>The request.</summary>
    private readonly Request req;

    /// <summary>The compilations.</summary>
    private readonly Workspace ws;

    /// <summary>The entities in the order of their first declaration: project, file, position.</summary>
    private readonly List<Entity> entities = [];

    /// <summary>The entities by the key of their symbol (see <see cref="Symbols.Key"/>).</summary>
    private readonly Dictionary<string, Entity> byKey = new(StringComparer.Ordinal);

    /// <summary>The entity of each declaration node, including each part of a partial type and each global statement.</summary>
    private readonly Dictionary<SyntaxNode, Entity> byDecl = [];

    /// <summary>The semantic model of each file, by its path relative to the root.</summary>
    private readonly Dictionary<string, SemanticModel> models = new(StringComparer.Ordinal);

    /// <summary>The files whose code the map shows, sorted.</summary>
    private readonly List<string> mapped = [];

    /// <summary>The files whose code makes tests, sorted.</summary>
    private readonly List<string> testFiles = [];

    /// <summary>Starts an extraction over built compilations.</summary>
    /// <param name="req">The request.</param>
    /// <param name="ws">The compilations.</param>
    public Extraction(Request req, Workspace ws)
    {
        this.req = req;
        this.ws = ws;
        foreach (var p in ws.Projects)
        {
            foreach (var f in p.Files)
            {
                if (p.IsTest || (req.Tests.Count > 0 && Glob.Matches(f, req.Tests)))
                {
                    testFiles.Add(f);
                }
                else
                {
                    mapped.Add(f);
                }
            }
        }
        mapped.Sort(StringComparer.Ordinal);
        testFiles.Sort(StringComparer.Ordinal);
    }

    /// <summary>Returns the semantic model of a file.</summary>
    /// <param name="file">The file, relative to the root.</param>
    private SemanticModel Model(string file)
    {
        if (!models.TryGetValue(file, out var m))
        {
            var tree = ws.Trees[file];
            m = ws.Compilations[ws.FileProject[file]].GetSemanticModel(tree);
            models[file] = m;
        }
        return m;
    }

    /// <summary>Returns the entity of a symbol from any compilation, or null for code outside the map.</summary>
    /// <param name="s">A symbol.</param>
    public Entity? Lookup(ISymbol? s)
    {
        if (s is null)
        {
            return null;
        }
        var key = Symbols.Key(Symbols.Canon(s));
        return key is not null && byKey.TryGetValue(key, out var e) ? e : null;
    }

    /// <summary>Walks every mapped file in order and makes the entities of its declarations.</summary>
    private void Collect()
    {
        foreach (var p in ws.Projects)
        {
            foreach (var f in p.Files)
            {
                if (!mapped.Contains(f))
                {
                    continue;
                }
                var root = (CompilationUnitSyntax)ws.Trees[f].GetRoot();
                var model = Model(f);
                var globals = root.Members.OfType<GlobalStatementSyntax>().ToList();
                if (globals.Count > 0 && model.GetEnclosingSymbol(globals[0].Statement.SpanStart) is IMethodSymbol main)
                {
                    var e = Add(main, globals[0], f, p, null, "Main", "function", "top-level statements", callable: true);
                    if (e is not null)
                    {
                        foreach (var g in globals)
                        {
                            byDecl[g] = e;
                        }
                    }
                }
                foreach (var m in root.Members)
                {
                    Visit(m, f, p, model, null, extension: false);
                }
            }
        }
        AssignIds();
    }

    /// <summary>Makes the entities of one member declaration and what it holds.</summary>
    /// <param name="node">The declaration.</param>
    /// <param name="file">Its file.</param>
    /// <param name="p">Its project.</param>
    /// <param name="model">Its file's semantic model.</param>
    /// <param name="owner">The type that holds it, or null.</param>
    /// <param name="extension">True inside an <c>extension</c> block, whose members belong to the class around it.</param>
    private void Visit(MemberDeclarationSyntax node, string file, Project p, SemanticModel model, Entity? owner, bool extension)
    {
        switch (node)
        {
            case BaseNamespaceDeclarationSyntax ns:
                foreach (var m in ns.Members)
                {
                    Visit(m, file, p, model, null, false);
                }
                break;
            case ExtensionBlockDeclarationSyntax block:
                foreach (var m in block.Members)
                {
                    Visit(m, file, p, model, owner, true);
                }
                break;
            case BaseTypeDeclarationSyntax or DelegateDeclarationSyntax:
                VisitType(node, file, p, model, owner);
                break;
            case BaseFieldDeclarationSyntax field:
                foreach (var v in field.Declaration.Variables)
                {
                    var s = model.GetDeclaredSymbol(v);
                    if (s is null)
                    {
                        continue;
                    }
                    var (kind, lk) = s switch
                    {
                        IEventSymbol => ("event", "event"),
                        IFieldSymbol { IsConst: true } => ("constant", "constant"),
                        _ => ("field", "field"),
                    };
                    Add(s, v, file, p, owner, s.Name, kind, lk, callable: false);
                }
                break;
            default:
                if (model.GetDeclaredSymbol(node) is { } sym)
                {
                    var (name, kind, lk, callable) = MemberKind(sym, node, extension);
                    Add(sym, node, file, p, owner, name, kind, lk, callable);
                }
                break;
        }
    }

    /// <summary>Makes the entity of a type, then of its primary constructor, its positional properties and its members.</summary>
    /// <param name="node">The type's declaration.</param>
    /// <param name="file">Its file.</param>
    /// <param name="p">Its project.</param>
    /// <param name="model">Its file's semantic model.</param>
    /// <param name="owner">The type around it, or null.</param>
    private void VisitType(MemberDeclarationSyntax node, string file, Project p, SemanticModel model, Entity? owner)
    {
        if (model.GetDeclaredSymbol(node) is not INamedTypeSymbol t)
        {
            return;
        }
        var (kind, lk) = KindOfType(t, node);
        var e = Add(t, node, file, p, owner, t.Name, kind, lk, callable: false);
        if (e is null)
        {
            return;
        }
        if (node is TypeDeclarationSyntax { ParameterList: { } plist } td)
        {
            var ctor = t.InstanceConstructors.FirstOrDefault(c => c.DeclaringSyntaxReferences.Any(r => r.GetSyntax() == td));
            if (ctor is not null)
            {
                Add(ctor, td, file, p, e, t.Name, "constructor", "primary constructor", callable: true, extraDecl: false);
            }
            if (t.IsRecord)
            {
                foreach (var param in plist.Parameters)
                {
                    var prop = t.GetMembers(param.Identifier.ValueText).OfType<IPropertySymbol>()
                        .FirstOrDefault(x => x.DeclaringSyntaxReferences.Any(r => r.GetSyntax() == param));
                    if (prop is not null)
                    {
                        Add(prop, param, file, p, e, prop.Name, "property", "positional property", callable: false);
                    }
                }
            }
        }
        switch (node)
        {
            case TypeDeclarationSyntax type:
                foreach (var m in type.Members)
                {
                    Visit(m, file, p, model, e, false);
                }
                break;
            case EnumDeclarationSyntax en:
                foreach (var m in en.Members)
                {
                    if (model.GetDeclaredSymbol(m) is { } s)
                    {
                        Add(s, m, file, p, e, s.Name, "constant", "enum member", callable: false);
                    }
                }
                break;
        }
    }

    /// <summary>Returns the neutral kind and the C# word of a type.</summary>
    /// <param name="t">The type.</param>
    /// <param name="node">Its declaration.</param>
    private static (string Kind, string LanguageKind) KindOfType(INamedTypeSymbol t, SyntaxNode node)
    {
        if (node is DelegateDeclarationSyntax)
        {
            return ("type", "delegate");
        }
        switch (t.TypeKind)
        {
            case TypeKind.Interface:
                return ("interface", "interface");
            case TypeKind.Enum:
                return ("enum", "enum");
            case TypeKind.Struct:
                return ("struct", t.IsRecord ? "record struct" : "struct");
        }
        if (t.IsRecord)
        {
            return ("class", "record");
        }
        for (var b = t.BaseType; b is not null; b = b.BaseType)
        {
            var full = b.ToDisplayString();
            if (full == "System.Exception")
            {
                return ("class", "exception");
            }
            if (full == "System.Attribute")
            {
                return ("class", "attribute");
            }
        }
        return ("class", t.IsStatic ? "static class" : "class");
    }

    /// <summary>Returns the name, neutral kind, C# word and whether code runs, for a member that is not a field.</summary>
    /// <param name="s">The member's symbol.</param>
    /// <param name="node">Its declaration.</param>
    /// <param name="extension">True inside an <c>extension</c> block.</param>
    private static (string Name, string Kind, string LanguageKind, bool Callable) MemberKind(ISymbol s, SyntaxNode node, bool extension)
    {
        var ext = extension ? "extension " : "";
        switch (node)
        {
            case ConstructorDeclarationSyntax c:
                return (c.Identifier.ValueText, "constructor", s.IsStatic ? "static constructor" : "constructor", true);
            case DestructorDeclarationSyntax d:
                return ("~" + d.Identifier.ValueText, "method", "finalizer", true);
            case OperatorDeclarationSyntax o:
                return ("operator " + o.OperatorToken.ValueText, "method", "operator", true);
            case ConversionOperatorDeclarationSyntax cv:
                return (cv.ImplicitOrExplicitKeyword.ValueText + " operator " + cv.Type, "method", "conversion operator", true);
            case IndexerDeclarationSyntax:
                return ("this[]", "property", "indexer", true);
            case PropertyDeclarationSyntax pr:
                return (pr.Identifier.ValueText, "property", ext + "property", HasBody(pr));
            case EventDeclarationSyntax ev:
                return (ev.Identifier.ValueText, "event", "event", true);
            case MethodDeclarationSyntax m:
                var lk = extension || (s is IMethodSymbol { IsExtensionMethod: true }) ? "extension method" : "method";
                return (m.Identifier.ValueText, "method", lk, true);
        }
        return (s.Name, "method", "method", true);
    }

    /// <summary>Reports whether a property runs code: an accessor with a body, an expression body, or no body at all in an interface or abstract property, which a call may reach through.</summary>
    /// <param name="pr">The property.</param>
    private static bool HasBody(PropertyDeclarationSyntax pr)
    {
        if (pr.ExpressionBody is not null)
        {
            return true;
        }
        if (pr.AccessorList is null)
        {
            return false;
        }
        if (pr.AccessorList.Accessors.Any(a => a.Body is not null || a.ExpressionBody is not null))
        {
            return true;
        }
        return pr.Modifiers.Any(SyntaxKind.AbstractKeyword) || pr.Parent is InterfaceDeclarationSyntax;
    }

    /// <summary>Makes an entity for a symbol, or adds a declaration to the entity of a partial symbol. Returns null for a symbol without a key.</summary>
    /// <param name="s">The symbol.</param>
    /// <param name="decl">The declaration.</param>
    /// <param name="file">Its file.</param>
    /// <param name="p">Its project.</param>
    /// <param name="owner">The type that holds it.</param>
    /// <param name="name">The name to show.</param>
    /// <param name="kind">The neutral kind.</param>
    /// <param name="lk">The C# word.</param>
    /// <param name="callable">Whether code runs in it.</param>
    /// <param name="extraDecl">Whether <paramref name="decl"/> maps to this entity in <see cref="byDecl"/>; false when it maps to another, such as a type's primary constructor.</param>
    private Entity? Add(ISymbol s, SyntaxNode decl, string file, Project p, Entity? owner, string name, string kind, string lk, bool callable, bool extraDecl = true)
    {
        var canon = Symbols.Canon(s);
        var key = Symbols.Key(canon);
        if (key is null)
        {
            return null;
        }
        if (byKey.TryGetValue(key, out var e))
        {
            e.Decls.Add(decl);
            if (extraDecl)
            {
                byDecl[decl] = e;
            }
            // The part with the doc comment gives the location, as readers look there first.
            if (DocReader.Find(DocNode(e.Decl)) is null && DocReader.Find(DocNode(decl)) is not null)
            {
                e.Decl = decl;
                e.File = file;
            }
            return e;
        }
        e = new Entity
        {
            Symbol = canon,
            Project = p,
            Decl = decl,
            File = file,
            Owner = owner,
            Namespace = Symbols.NamespaceOf(owner?.Top.Symbol ?? canon),
            Name = name,
            Kind = kind,
            LanguageKind = lk,
            Callable = callable,
        };
        e.Decls.Add(decl);
        if (extraDecl)
        {
            byDecl[decl] = e;
        }
        byKey[key] = e;
        entities.Add(e);
        return e;
    }

    /// <summary>Returns the node that carries a declaration's doc comment: the field for one of its variables.</summary>
    /// <param name="decl">A declaration.</param>
    private static SyntaxNode DocNode(SyntaxNode decl) =>
        decl is VariableDeclaratorSyntax { Parent.Parent: BaseFieldDeclarationSyntax f } ? f : decl;

    /// <summary>Gives each entity its ID: <c>cs:&lt;namespace&gt;#&lt;path&gt;</c>, with <c>@file:line</c> on a second declaration of one name, and <c>:column</c> after that when the line's ID is taken.</summary>
    private void AssignIds()
    {
        var taken = new HashSet<string>(StringComparer.Ordinal);
        foreach (var e in entities)
        {
            var id = "cs:" + e.Namespace + "#" + e.Path;
            if (!taken.Add(id))
            {
                id += "@" + RepoPath(e.File) + ":" + Line(e.Decl);
                if (!taken.Add(id))
                {
                    id += ":" + (e.Decl.GetLocation().GetLineSpan().StartLinePosition.Character + 1);
                    taken.Add(id);
                }
            }
            e.Id = id;
        }
    }

    /// <summary>Returns a file's path relative to the repository root.</summary>
    /// <param name="file">The file, relative to the root.</param>
    private string RepoPath(string file)
    {
        var rel = Path.GetRelativePath(req.RepoRoot, Path.Combine(req.Root, file)).Replace('\\', '/');
        return rel;
    }

    /// <summary>Returns the first line of a node, from 1, without its leading trivia.</summary>
    /// <param name="node">A node.</param>
    private static int Line(SyntaxNode node) => node.GetLocation().GetLineSpan().StartLinePosition.Line + 1;

    /// <summary>Returns the last line of a node, from 1.</summary>
    /// <param name="node">A node.</param>
    private static int EndLine(SyntaxNode node) => node.GetLocation().GetLineSpan().EndLinePosition.Line + 1;
}
