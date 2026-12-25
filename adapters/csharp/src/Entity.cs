// One declared thing of the project, as the adapter tracks it between
// Roslyn's symbol and the symbol that it writes, and the helpers that name
// Roslyn's symbols the same way in every compilation.

using Microsoft.CodeAnalysis;

namespace Acu.Adapter.CSharp;

/// <summary>Tracks one declared thing of the project: its Roslyn symbol, its declarations and its output.</summary>
public sealed class Entity
{
    /// <summary>The Roslyn symbol, in its canonical form (see <see cref="Symbols.Canon"/>).</summary>
    public required ISymbol Symbol { get; init; }

    /// <summary>The project that declares it.</summary>
    public required Project Project { get; init; }

    /// <summary>The declaration that gives the location and the doc.</summary>
    public required SyntaxNode Decl { get; set; }

    /// <summary>Every declaration: more than one for a partial type or method.</summary>
    public List<SyntaxNode> Decls { get; } = [];

    /// <summary>The file of <see cref="Decl"/>, relative to the root.</summary>
    public required string File { get; set; }

    /// <summary>The symbol that owns it; null for a type at the top of a namespace.</summary>
    public Entity? Owner { get; init; }

    /// <summary>The namespace, or <c>&lt;global&gt;</c>.</summary>
    public required string Namespace { get; init; }

    /// <summary>The declared name, as the map shows it.</summary>
    public required string Name { get; init; }

    /// <summary>The neutral kind, such as <c>class</c>.</summary>
    public required string Kind { get; init; }

    /// <summary>The C# word, such as "record".</summary>
    public required string LanguageKind { get; init; }

    /// <summary>The path inside the namespace, such as <c>Library.Borrow</c>.</summary>
    public string Path => Owner is null ? Name : Owner.Path + "." + Name;

    /// <summary>The ID, set once every declaration is known.</summary>
    public string Id { get; set; } = "";

    /// <summary>True when its code runs: a method, constructor, accessor or the top-level statements.</summary>
    public bool Callable { get; init; }

    /// <summary>The top-level type that holds it, or itself.</summary>
    public Entity Top => Owner is null ? this : Owner.Top;

    /// <summary>The ID of its namespace's unit, set with the containers.</summary>
    public string Unit { get; set; } = "";
}

/// <summary>Names Roslyn's symbols the same way in every compilation.</summary>
public static class Symbols
{
    /// <summary>The form of a type that readers see: no namespaces, keywords for built-in types, <c>?</c> for nullable references.</summary>
    public static readonly SymbolDisplayFormat TypeFormat = new(
        globalNamespaceStyle: SymbolDisplayGlobalNamespaceStyle.Omitted,
        typeQualificationStyle: SymbolDisplayTypeQualificationStyle.NameAndContainingTypes,
        genericsOptions: SymbolDisplayGenericsOptions.IncludeTypeParameters,
        miscellaneousOptions: SymbolDisplayMiscellaneousOptions.UseSpecialTypes
            | SymbolDisplayMiscellaneousOptions.IncludeNullableReferenceTypeModifier
            | SymbolDisplayMiscellaneousOptions.UseErrorTypeSymbolName
            | SymbolDisplayMiscellaneousOptions.EscapeKeywordIdentifiers);

    /// <summary>Returns the one symbol that stands for a declaration: the original definition, the definition part of a partial member, the method behind an extension call, and the property or event behind an accessor.</summary>
    /// <param name="s">A symbol from any compilation.</param>
    public static ISymbol Canon(ISymbol s)
    {
        s = s.OriginalDefinition;
        if (s is IMethodSymbol m)
        {
            if (m.ReducedFrom is { } r)
            {
                m = r;
            }
            if (m.PartialDefinitionPart is { } def)
            {
                m = def;
            }
            if (m.MethodKind is MethodKind.PropertyGet or MethodKind.PropertySet or MethodKind.EventAdd or MethodKind.EventRemove or MethodKind.EventRaise && m.AssociatedSymbol is { } assoc)
            {
                return Canon(assoc);
            }
            return m.OriginalDefinition;
        }
        if (s is IPropertySymbol p && p.PartialDefinitionPart is { } pdef)
        {
            return pdef;
        }
        return s;
    }

    /// <summary>Returns a key that names a symbol across compilations: its assembly, whose name one project holds (see <see cref="Project.Assembly"/>), and its documentation ID; null for a symbol without one.</summary>
    /// <param name="s">A canonical symbol.</param>
    public static string? Key(ISymbol s)
    {
        var id = s.GetDocumentationCommentId();
        if (string.IsNullOrEmpty(id) || s.ContainingAssembly is null)
        {
            return null;
        }
        return s.ContainingAssembly.Name + "|" + id;
    }

    /// <summary>Returns the namespace of a symbol as the map writes it: its full name, or <c>&lt;global&gt;</c>.</summary>
    /// <param name="s">A symbol.</param>
    public static string NamespaceOf(ISymbol s)
    {
        var ns = s.ContainingNamespace;
        return ns is null || ns.IsGlobalNamespace ? "<global>" : ns.ToDisplayString();
    }

    /// <summary>Reports whether code outside the namespace may use a symbol: it and every type around it are neither private nor local to a file.</summary>
    /// <param name="s">A symbol.</param>
    public static bool Exported(ISymbol s)
    {
        for (var c = s; c is not null and not INamespaceSymbol; c = c.ContainingType)
        {
            if (c.DeclaredAccessibility is Accessibility.Private or Accessibility.NotApplicable)
            {
                return false;
            }
            if (c is INamedTypeSymbol { IsFileLocal: true })
            {
                return false;
            }
        }
        return true;
    }
}
