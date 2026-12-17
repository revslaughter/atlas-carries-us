// Writes the containers and the symbols of an extraction: projects,
// namespaces and files, and each entity's kind, signature, type, doc,
// modifiers and attributes.

using System.Text;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace Acu.Adapter.CSharp;

/// <summary>Writes containers and symbols.</summary>
public sealed partial class Extraction
{
    /// <summary>The containers, by ID.</summary>
    private readonly SortedDictionary<string, Container> containers = new(StringComparer.Ordinal);

    /// <summary>The unit of each mapped file that holds a declaration: the unit of its first top-level declaration.</summary>
    private readonly Dictionary<string, string> fileUnit = new(StringComparer.Ordinal);

    /// <summary>The project container of each project.</summary>
    private readonly Dictionary<Project, string> projectId = [];

    /// <summary>The finished doc of each entity, so an inherited doc reads its source once.</summary>
    private readonly Dictionary<Entity, Doc?> docs = [];

    /// <summary>The entities whose doc the reader is reading, to stop a loop of inherited docs.</summary>
    private readonly HashSet<Entity> reading = [];

    /// <summary>Makes the containers: a project, a unit per namespace in a project, and a file per mapped file that declares something.</summary>
    private void MakeContainers()
    {
        var unitFiles = new Dictionary<string, SortedSet<string>>(StringComparer.Ordinal);
        var firstDecl = new Dictionary<string, (int Line, string Unit)>(StringComparer.Ordinal);
        foreach (var e in entities.Where(e => e.Owner is null))
        {
            if (!projectId.TryGetValue(e.Project, out var pid))
            {
                pid = "cs:proj:" + e.Project.Name;
                if (containers.ContainsKey(pid))
                {
                    pid += "@" + e.Project.RelFile;
                }
                projectId[e.Project] = pid;
                containers[pid] = new Container
                {
                    Id = pid,
                    Kind = "package",
                    LanguageKind = e.Project.RelFile.Length > 0 ? "project" : "folder",
                    Name = e.Project.Name,
                    Path = RepoDir(e.Project.RelDir),
                    Language = "cs",
                    Doc = ProjectDoc(e.Project),
                };
            }
            var global = e.Namespace == "<global>";
            var uid = "cs:ns:" + e.Project.Name + "/" + e.Namespace;
            e.Unit = uid;
            if (!containers.ContainsKey(uid))
            {
                containers[uid] = new Container
                {
                    Id = uid,
                    Kind = "namespace",
                    LanguageKind = global ? "global namespace" : "namespace",
                    Name = global ? e.Project.Name : e.Namespace,
                    Parent = pid,
                    Language = "cs",
                    Unit = true,
                };
                unitFiles[uid] = new SortedSet<string>(StringComparer.Ordinal);
            }
            foreach (var d in e.Decls)
            {
                var f = FileOf(d);
                unitFiles[uid].Add(f);
                var line = Line(d);
                if (!firstDecl.TryGetValue(f, out var first) || line < first.Line)
                {
                    firstDecl[f] = (line, uid);
                }
            }
        }
        // A file sits in the unit of its first top-level declaration, so the
        // second file of a partial type gets a container too.
        foreach (var (f, first) in firstDecl)
        {
            fileUnit[f] = first.Unit;
        }
        foreach (var e in entities.Where(e => e.Owner is not null))
        {
            e.Unit = e.Top.Unit;
        }
        foreach (var (uid, files) in unitFiles)
        {
            containers[uid].Path = RepoDir(CommonDir(files));
        }
        foreach (var f in mapped)
        {
            if (!fileUnit.TryGetValue(f, out var uid))
            {
                continue;
            }
            var path = RepoPath(f);
            containers["cs:file:" + path] = new Container
            {
                Id = "cs:file:" + path,
                Kind = "file",
                LanguageKind = "file",
                Name = Path.GetFileName(f),
                Path = path,
                Parent = uid,
                Language = "cs",
            };
        }
    }

    /// <summary>Returns the file of a declaration, relative to the root.</summary>
    /// <param name="node">A declaration.</param>
    private string FileOf(SyntaxNode node) => Workspace.RelPath(node.SyntaxTree, req.Root);

    /// <summary>Returns a folder's path relative to the repository root, or <c>.</c> for the root.</summary>
    /// <param name="relDir">A folder relative to the root.</param>
    private string RepoDir(string relDir)
    {
        var rel = Path.GetRelativePath(req.RepoRoot, Path.Combine(req.Root, relDir)).Replace('\\', '/');
        return rel.Length == 0 ? "." : rel;
    }

    /// <summary>Returns the deepest folder that holds every file.</summary>
    /// <param name="files">Files relative to the root.</param>
    private static string CommonDir(IEnumerable<string> files)
    {
        string? common = null;
        foreach (var f in files)
        {
            var dir = ProjectFinder.ParentDir(f);
            if (common is null)
            {
                common = dir;
                continue;
            }
            while (common.Length > 0 && dir != common && !dir.StartsWith(common + "/", StringComparison.Ordinal))
            {
                common = ProjectFinder.ParentDir(common);
            }
        }
        return common ?? "";
    }

    /// <summary>Returns a project's doc from its <c>Description</c> property.</summary>
    /// <param name="p">The project.</param>
    private static Doc? ProjectDoc(Project p)
    {
        if (p.Prop("Description") is not { } text)
        {
            return null;
        }
        var escaped = DocReader.Escape(System.Text.RegularExpressions.Regex.Replace(text, @"\s+", " ").Trim());
        return new Doc
        {
            Raw = text,
            Format = "plain",
            Summary = DocReader.FirstSentence(escaped),
            Description = [new Block { Type = "paragraph", Text = escaped }],
        };
    }

    /// <summary>Writes the symbol of each entity.</summary>
    private List<Symbol> MakeSymbols()
    {
        var list = new List<Symbol>();
        foreach (var e in entities)
        {
            var s = new Symbol
            {
                Id = e.Id,
                Kind = e.Kind,
                LanguageKind = e.LanguageKind,
                Name = e.Name,
                Parent = e.Owner?.Id ?? (fileUnit.TryGetValue(e.File, out var fu) && fu == e.Unit ? "cs:file:" + RepoPath(e.File) : e.Unit),
                Language = "cs",
                Exported = Symbols.Exported(e.Symbol),
                Location = LocationOf(e),
                Doc = DocOf(e),
            };
            FillShape(e, s);
            list.Add(s);
        }
        return list;
    }

    /// <summary>Returns where an entity's declaration sits; the top-level statements span from the first statement to the last.</summary>
    /// <param name="e">The entity.</param>
    private Location LocationOf(Entity e)
    {
        var decl = e.Decl;
        var end = EndLine(decl);
        if (decl is GlobalStatementSyntax)
        {
            end = e.Decls.Concat(byDecl.Where(kv => kv.Value == e).Select(kv => kv.Key)).Max(EndLine);
        }
        if (decl is VariableDeclaratorSyntax { Parent.Parent: BaseFieldDeclarationSyntax f } && f.Declaration.Variables.Count == 1)
        {
            decl = f;
            end = EndLine(f);
        }
        var line = Line(decl);
        return new Location { Path = RepoPath(e.File), Line = line, EndLine = end };
    }

    /// <summary>Fills the parts of a symbol that depend on its kind: signature, type, value, type parameters, modifiers, attributes and outside bases.</summary>
    /// <param name="e">The entity.</param>
    /// <param name="s">Its symbol.</param>
    private void FillShape(Entity e, Symbol s)
    {
        var sym = e.Symbol;
        switch (sym)
        {
            case INamedTypeSymbol t:
                if (e.Decl is TypeDeclarationSyntax { TypeParameterList: { } tpl })
                {
                    s.TypeParams = tpl.ToString();
                }
                else if (e.Decl is DelegateDeclarationSyntax { TypeParameterList: { } dtpl })
                {
                    s.TypeParams = dtpl.ToString();
                }
                if (t.DelegateInvokeMethod is { } invoke)
                {
                    s.Signature = SignatureOf(invoke, e.Decl);
                }
                s.Satisfies = Nonempty(OutsideBases(e));
                break;
            case IMethodSymbol m when e.LanguageKind != "top-level statements":
                s.Signature = SignatureOf(m, e.Decl);
                if (e.Decl is MethodDeclarationSyntax { TypeParameterList: { } mtpl })
                {
                    s.Signature.TypeParams = mtpl.ToString();
                }
                break;
            case IPropertySymbol pr:
                if (pr.IsIndexer)
                {
                    s.Signature = SignatureOf(pr.Parameters, pr.Type, e.Decl);
                }
                else
                {
                    s.Type = TypeTextOf(pr.Type);
                }
                break;
            case IFieldSymbol f:
                if (f.ContainingType.TypeKind != TypeKind.Enum)
                {
                    s.Type = TypeTextOf(f.Type);
                }
                if (f.IsConst || f.ContainingType.TypeKind == TypeKind.Enum)
                {
                    s.Value = ValueOf(e.Decl, f);
                }
                break;
            case IEventSymbol ev:
                s.Type = TypeTextOf(ev.Type);
                break;
        }
        s.Modifiers = Nonempty(ModifiersOf(e));
        s.Annotations = Nonempty(AttributesOf(e));
    }

    /// <summary>Returns null for an empty list, so the writer leaves the field out.</summary>
    /// <param name="list">A list.</param>
    private static List<string>? Nonempty(List<string> list) => list.Count > 0 ? list : null;

    /// <summary>Returns the base types and interfaces that a type's declarations name, as written, when the map does not hold them.</summary>
    /// <param name="e">A type's entity.</param>
    private List<string> OutsideBases(Entity e)
    {
        var outside = new List<string>();
        foreach (var d in e.Decls.OfType<BaseTypeDeclarationSyntax>())
        {
            if (d.BaseList is null)
            {
                continue;
            }
            var model = Model(FileOf(d));
            foreach (var b in d.BaseList.Types)
            {
                var t = model.GetTypeInfo(b.Type).Type;
                if (t is null || Lookup(t) is null)
                {
                    var text = Collapse(b.Type.ToString());
                    if (!outside.Contains(text))
                    {
                        outside.Add(text);
                    }
                }
            }
        }
        return outside;
    }

    /// <summary>Returns the signature of a method, constructor, operator or delegate.</summary>
    /// <param name="m">The method.</param>
    /// <param name="decl">Its declaration, for defaults and the text.</param>
    private Signature SignatureOf(IMethodSymbol m, SyntaxNode decl)
    {
        var result = m.MethodKind is MethodKind.Constructor or MethodKind.StaticConstructor || m.ReturnsVoid ? null : m.ReturnType;
        return SignatureOf(m.Parameters, result, decl);
    }

    /// <summary>Returns a signature from parameters and a result type.</summary>
    /// <param name="parameters">The parameters.</param>
    /// <param name="result">The result type, or null for none.</param>
    /// <param name="decl">The declaration, for defaults and the text.</param>
    private Signature SignatureOf(IEnumerable<IParameterSymbol> parameters, ITypeSymbol? result, SyntaxNode decl)
    {
        var sig = new Signature { Text = HeaderText(decl) };
        foreach (var p in parameters)
        {
            var refKind = p.RefKind switch
            {
                RefKind.Ref => "ref ",
                RefKind.Out => "out ",
                RefKind.In => "in ",
                RefKind.RefReadOnlyParameter => "ref readonly ",
                _ => "",
            };
            var tt = TypeTextOf(p.Type);
            var syntax = p.DeclaringSyntaxReferences.Select(r => r.GetSyntax()).OfType<ParameterSyntax>().FirstOrDefault();
            sig.Params.Add(new Param
            {
                Name = p.Name,
                Type = refKind + tt.Text,
                Refs = tt.Refs,
                Optional = p.IsOptional || p.HasExplicitDefaultValue ? true : null,
                Rest = p.IsParams ? true : null,
                Default = syntax?.Default is { } dflt ? Collapse(dflt.Value.ToString()) : null,
            });
        }
        if (result is not null)
        {
            var rt = TypeTextOf(result);
            sig.Results.Add(new Param { Type = rt.Text, Refs = rt.Refs });
        }
        return sig;
    }

    /// <summary>Returns a type as readers see it, with the IDs of the project's types that it names.</summary>
    /// <param name="t">The type.</param>
    private TypeText TypeTextOf(ITypeSymbol t)
    {
        var refs = new SortedSet<string>(StringComparer.Ordinal);
        TypeRefs(t, refs, 0);
        return new TypeText { Text = t.ToDisplayString(Symbols.TypeFormat), Refs = refs.Count > 0 ? [.. refs] : null };
    }

    /// <summary>Collects the IDs of the project's types that a type names, through type arguments, arrays and pointers.</summary>
    /// <param name="t">The type.</param>
    /// <param name="refs">Receives the IDs.</param>
    /// <param name="depth">The depth so far, to stop on a very deep type.</param>
    private void TypeRefs(ITypeSymbol t, SortedSet<string> refs, int depth)
    {
        if (depth > 16)
        {
            return;
        }
        switch (t)
        {
            case IArrayTypeSymbol a:
                TypeRefs(a.ElementType, refs, depth + 1);
                break;
            case IPointerTypeSymbol p:
                TypeRefs(p.PointedAtType, refs, depth + 1);
                break;
            case INamedTypeSymbol n:
                if (Lookup(n) is { } e)
                {
                    refs.Add(e.Id);
                }
                foreach (var arg in n.TypeArguments)
                {
                    TypeRefs(arg, refs, depth + 1);
                }
                break;
        }
    }

    /// <summary>Returns the value of a constant or enum member: its initializer as written, else the computed value, cut to 80 characters.</summary>
    /// <param name="decl">The declaration.</param>
    /// <param name="f">The field.</param>
    private static string? ValueOf(SyntaxNode decl, IFieldSymbol f)
    {
        var text = decl switch
        {
            VariableDeclaratorSyntax { Initializer: { } init } => init.Value.ToString(),
            EnumMemberDeclarationSyntax { EqualsValue: { } eq } => eq.Value.ToString(),
            _ => f.HasConstantValue ? Convert.ToString(f.ConstantValue, System.Globalization.CultureInfo.InvariantCulture) : null,
        };
        if (text is null)
        {
            return null;
        }
        text = Collapse(text);
        return text.Length > 80 ? text[..80] : text;
    }

    /// <summary>Returns the modifier keywords written on every declaration of an entity, sorted.</summary>
    /// <param name="e">The entity.</param>
    private static List<string> ModifiersOf(Entity e)
    {
        var words = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var d in e.Decls)
        {
            var mods = d switch
            {
                MemberDeclarationSyntax m when !(e.LanguageKind == "primary constructor") => m.Modifiers,
                VariableDeclaratorSyntax { Parent.Parent: BaseFieldDeclarationSyntax f } => f.Modifiers,
                ParameterSyntax ps => ps.Modifiers,
                _ => default,
            };
            foreach (var m in mods)
            {
                words.Add(m.ValueText);
            }
        }
        return [.. words];
    }

    /// <summary>Returns an entity's attributes as written, one per item, in source order.</summary>
    /// <param name="e">The entity.</param>
    private static List<string> AttributesOf(Entity e)
    {
        var list = new List<string>();
        foreach (var d in e.Decls)
        {
            var lists = d switch
            {
                MemberDeclarationSyntax m when e.LanguageKind != "primary constructor" => m.AttributeLists,
                VariableDeclaratorSyntax { Parent.Parent: BaseFieldDeclarationSyntax f } => f.AttributeLists,
                ParameterSyntax ps => ps.AttributeLists,
                _ => default,
            };
            foreach (var al in lists)
            {
                var target = al.Target is null ? "" : al.Target.Identifier.ValueText + ": ";
                foreach (var a in al.Attributes)
                {
                    list.Add("[" + target + Collapse(a.ToString()) + "]");
                }
            }
        }
        return list;
    }

    /// <summary>Returns a declaration's header as written, on one line: no attributes, body, accessors or initializer.</summary>
    /// <param name="decl">The declaration.</param>
    private static string HeaderText(SyntaxNode decl)
    {
        var skip = new List<SyntaxNode>();
        SyntaxToken? stop = null;
        switch (decl)
        {
            case BaseMethodDeclarationSyntax m:
                skip.AddRange(m.AttributeLists);
                if (m.Body is not null) skip.Add(m.Body);
                if (m.ExpressionBody is not null) skip.Add(m.ExpressionBody);
                if (m is ConstructorDeclarationSyntax { Initializer: { } init }) skip.Add(init);
                stop = m.SemicolonToken;
                break;
            case BasePropertyDeclarationSyntax p:
                skip.AddRange(p.AttributeLists);
                if (p.AccessorList is not null) skip.Add(p.AccessorList);
                if (p is IndexerDeclarationSyntax { ExpressionBody: { } ie }) skip.Add(ie);
                break;
            case DelegateDeclarationSyntax dd:
                skip.AddRange(dd.AttributeLists);
                stop = dd.SemicolonToken;
                break;
            case TypeDeclarationSyntax td:
                // A primary constructor: the type's header up to its parameter list.
                var sb0 = new StringBuilder();
                foreach (var tok in td.DescendantTokens())
                {
                    if (tok.SpanStart < td.Modifiers.FullSpan.Start && td.Modifiers.Count > 0)
                    {
                        continue;
                    }
                    if (td.Modifiers.Count == 0 && tok.SpanStart < td.Keyword.SpanStart)
                    {
                        continue;
                    }
                    if (td.ParameterList is not null && tok.SpanStart >= td.ParameterList.Span.End)
                    {
                        break;
                    }
                    Join(sb0, tok);
                }
                return sb0.ToString();
        }
        var sb = new StringBuilder();
        foreach (var tok in decl.DescendantTokens())
        {
            if (stop is { } st && tok == st)
            {
                continue;
            }
            if (skip.Any(n => n.FullSpan.Contains(tok.SpanStart)))
            {
                continue;
            }
            if (tok.IsKind(SyntaxKind.EqualsToken) && tok.Parent is EqualsValueClauseSyntax { Parent: PropertyDeclarationSyntax })
            {
                break;
            }
            Join(sb, tok);
        }
        return sb.ToString();
    }

    /// <summary>Adds a token to header text, with one space where the source has white space.</summary>
    /// <param name="sb">The text so far.</param>
    /// <param name="tok">The token.</param>
    private static void Join(StringBuilder sb, SyntaxToken tok)
    {
        if (sb.Length > 0 && (tok.LeadingTrivia.Any(t => t.IsKind(SyntaxKind.WhitespaceTrivia) || t.IsKind(SyntaxKind.EndOfLineTrivia))
            || tok.GetPreviousToken().TrailingTrivia.Any(t => t.IsKind(SyntaxKind.WhitespaceTrivia) || t.IsKind(SyntaxKind.EndOfLineTrivia))))
        {
            sb.Append(' ');
        }
        sb.Append(tok.Text);
    }

    /// <summary>Turns every run of white space into one space.</summary>
    /// <param name="text">Text as written.</param>
    private static string Collapse(string text) => System.Text.RegularExpressions.Regex.Replace(text, @"\s+", " ").Trim();

    /// <summary>Returns an entity's doc: its own comment, a record parameter's <c>param</c> text, or a doc that <c>inheritdoc</c> copies.</summary>
    /// <param name="e">The entity.</param>
    private Doc? DocOf(Entity e)
    {
        if (docs.TryGetValue(e, out var done))
        {
            return done;
        }
        if (!reading.Add(e))
        {
            return null;
        }
        Doc? doc = null;
        if (e.Decl is ParameterSyntax ps)
        {
            doc = ParamDoc(e, ps);
        }
        else if (DocReader.Find(DocNode(e.Decl)) is { } trivia)
        {
            var reader = new DocReader(Model(FileOf(e.Decl)), s => Lookup(s)?.Id);
            var parsed = reader.Read(trivia);
            doc = parsed.Doc;
            if (parsed.Inherits)
            {
                doc = Inherit(e, parsed);
            }
        }
        if (doc is not null && e.Symbol.GetAttributes().FirstOrDefault(a => a.AttributeClass?.Name == "ObsoleteAttribute") is { } obsolete)
        {
            doc.Deprecated = obsolete.ConstructorArguments.FirstOrDefault().Value is string msg ? DocReader.Escape(msg) : "";
        }
        reading.Remove(e);
        docs[e] = doc;
        return doc;
    }

    /// <summary>Returns the doc of a record's positional property: the record's <c>param</c> text for it.</summary>
    /// <param name="e">The property's entity.</param>
    /// <param name="ps">The parameter that declares it.</param>
    private Doc? ParamDoc(Entity e, ParameterSyntax ps)
    {
        if (e.Owner is null || DocOf(e.Owner) is not { Params: { } map } || !map.TryGetValue(ps.Identifier.ValueText, out var text))
        {
            return null;
        }
        return new Doc
        {
            Raw = text,
            Format = "xmldoc",
            Summary = DocReader.FirstSentence(text),
            Description = [new Block { Type = "paragraph", Text = text }],
        };
    }

    /// <summary>Fills a doc that holds <c>inheritdoc</c> from the doc it names, the member it overrides or implements, or the base type; a tag says where the text came from.</summary>
    /// <param name="e">The entity.</param>
    /// <param name="own">Its own comment, read.</param>
    private Doc Inherit(Entity e, DocReader.Parsed own)
    {
        var from = own.InheritFrom ?? InheritSource(e.Symbol);
        var doc = own.Doc;
        var source = from is null ? null : Lookup(from);
        var label = from is null ? null : from.ToDisplayString(SymbolDisplayFormat.CSharpShortErrorMessageFormat);
        if (source is null)
        {
            (doc.Tags ??= []).Add(new Tag
            {
                Name = "inheritdoc",
                Text = label is null ? "Inherits a doc that the adapter cannot find." : "Inherits the doc of " + DocReader.CodeSpan(label) + ", which the map does not hold.",
            });
            return doc;
        }
        var src = DocOf(source);
        if (src is not null)
        {
            if (!own.HasSummary)
            {
                doc.Summary = src.Summary;
                doc.Description = [.. src.Description];
            }
            doc.Returns ??= src.Returns;
            if (src.Params is not null)
            {
                doc.Params ??= new(StringComparer.Ordinal);
                foreach (var (k, v) in src.Params)
                {
                    doc.Params.TryAdd(k, v);
                }
            }
            if (src.TypeParams is not null)
            {
                doc.TypeParams ??= new(StringComparer.Ordinal);
                foreach (var (k, v) in src.TypeParams)
                {
                    doc.TypeParams.TryAdd(k, v);
                }
            }
            doc.Throws ??= src.Throws;
            doc.Examples ??= src.Examples;
            doc.SeeAlso ??= src.SeeAlso;
        }
        (doc.Tags ??= []).Add(new Tag { Name = "inheritdoc", Text = "Copied from [" + DocReader.Escape(source.Path) + "](sym:" + source.Id + ")." });
        return doc;
    }

    /// <summary>Returns the symbol whose doc an <c>inheritdoc</c> without <c>cref</c> copies: the overridden member, the implemented interface member, or the base type.</summary>
    /// <param name="s">The symbol with the <c>inheritdoc</c>.</param>
    private static ISymbol? InheritSource(ISymbol s)
    {
        switch (s)
        {
            case IMethodSymbol { OverriddenMethod: { } om }:
                return om;
            case IPropertySymbol { OverriddenProperty: { } op }:
                return op;
            case IEventSymbol { OverriddenEvent: { } oe }:
                return oe;
            case INamedTypeSymbol t:
                return t.BaseType is { SpecialType: SpecialType.None } b && b.TypeKind == TypeKind.Class && b.ToDisplayString() != "object"
                    ? b
                    : t.Interfaces.FirstOrDefault();
        }
        if (s.ContainingType is { } owner)
        {
            foreach (var iface in owner.AllInterfaces)
            {
                foreach (var m in iface.GetMembers())
                {
                    if (SymbolEqualityComparer.Default.Equals(owner.FindImplementationForInterfaceMember(m), s))
                    {
                        return m;
                    }
                }
            }
        }
        return null;
    }
}
