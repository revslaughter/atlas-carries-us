// Reads XML documentation comments (///) from Roslyn's syntax tree and turns
// them into the data format's normal form: blocks and the inline subset,
// with each cref resolved to a symbol link where the map holds the symbol.

using System.Text;
using System.Text.RegularExpressions;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

namespace Acu.Adapter.CSharp;

/// <summary>Turns the XML doc comment of one declaration into a <see cref="Doc"/>.</summary>
/// <param name="model">The semantic model of the declaration's file, which binds each <c>cref</c>.</param>
/// <param name="idOf">Returns the map's ID of a symbol, or null for code outside the map.</param>
public sealed partial class DocReader(SemanticModel model, Func<ISymbol, string?> idOf)
{
    /// <summary>The words before a full stop that end no sentence.</summary>
    [GeneratedRegex(@"(\be\.g|\bi\.e|\betc|\bvs|\bcf|\bNo)$", RegexOptions.IgnoreCase)]
    private static partial Regex Abbreviation();

    /// <summary>A full stop, question mark or exclamation mark before a space or the end.</summary>
    [GeneratedRegex(@"[.!?](?=\s|$)")]
    private static partial Regex SentenceEnd();

    /// <summary>A run of white space.</summary>
    [GeneratedRegex(@"\s+")]
    private static partial Regex Space();

    /// <summary>A blank line inside text: a paragraph break.</summary>
    [GeneratedRegex(@"\n[ \t]*\n")]
    private static partial Regex BlankLine();

    /// <summary>The parts of a doc comment that the reader found, before an inherited doc fills the gaps.</summary>
    public sealed class Parsed
    {
        /// <summary>The doc in the normal form.</summary>
        public Doc Doc { get; } = new();

        /// <summary>True when the comment holds <c>&lt;inheritdoc/&gt;</c>.</summary>
        public bool Inherits { get; set; }

        /// <summary>The symbol that an <c>inheritdoc cref</c> names, if any.</summary>
        public ISymbol? InheritFrom { get; set; }

        /// <summary>True when the comment holds its own summary.</summary>
        public bool HasSummary { get; set; }
    }

    /// <summary>Finds the doc comment in front of a declaration, or null.</summary>
    /// <param name="decl">The declaration; for a field's variable, the field.</param>
    public static DocumentationCommentTriviaSyntax? Find(SyntaxNode decl) =>
        decl.GetLeadingTrivia()
            .Where(t => t.IsKind(SyntaxKind.SingleLineDocumentationCommentTrivia) || t.IsKind(SyntaxKind.MultiLineDocumentationCommentTrivia))
            .Select(t => t.GetStructure())
            .OfType<DocumentationCommentTriviaSyntax>()
            .LastOrDefault();

    /// <summary>Returns the comment as written, without <c>///</c> or <c>/** */</c>.</summary>
    /// <param name="d">The doc comment.</param>
    public static string Raw(DocumentationCommentTriviaSyntax d)
    {
        var text = d.ToFullString().Replace("\r\n", "\n");
        var lines = new List<string>();
        foreach (var line in text.Split('\n'))
        {
            var t = line.TrimStart();
            if (t.StartsWith("///", StringComparison.Ordinal))
            {
                t = t[3..];
            }
            else if (t.StartsWith("/**", StringComparison.Ordinal))
            {
                t = t[3..];
            }
            else if (t.StartsWith('*') && !t.StartsWith("*/", StringComparison.Ordinal))
            {
                t = t[1..];
            }
            if (t.EndsWith("*/", StringComparison.Ordinal))
            {
                t = t[..^2];
            }
            if (t.StartsWith(' '))
            {
                t = t[1..];
            }
            lines.Add(t.TrimEnd());
        }
        while (lines.Count > 0 && lines[^1].Length == 0)
        {
            lines.RemoveAt(lines.Count - 1);
        }
        while (lines.Count > 0 && lines[0].Length == 0)
        {
            lines.RemoveAt(0);
        }
        return string.Join("\n", lines);
    }

    /// <summary>Reads one doc comment into the normal form.</summary>
    /// <param name="d">The doc comment.</param>
    public Parsed Read(DocumentationCommentTriviaSyntax d)
    {
        var p = new Parsed();
        var doc = p.Doc;
        doc.Raw = Raw(d);
        var summary = new List<Block>();
        var remarks = new List<Block>();
        var loose = new List<XmlNodeSyntax>();
        foreach (var node in d.Content)
        {
            var name = ElementName(node);
            if (name is null)
            {
                loose.Add(node);
                continue;
            }
            var content = Content(node);
            switch (name)
            {
                case "summary":
                    p.HasSummary = true;
                    summary.AddRange(Blocks(content));
                    break;
                case "remarks":
                    remarks.AddRange(Blocks(content));
                    break;
                case "param" when Attr(node, "name") is { } pn:
                    (doc.Params ??= new(StringComparer.Ordinal))[pn] = Inline(content);
                    break;
                case "typeparam" when Attr(node, "name") is { } tn:
                    (doc.TypeParams ??= new(StringComparer.Ordinal))[tn] = Inline(content);
                    break;
                case "returns" or "value":
                    doc.Returns = Inline(content);
                    break;
                case "exception":
                    (doc.Throws ??= []).Add(new Throw { Type = CrefLabel(node), Text = Inline(content) });
                    break;
                case "example":
                    (doc.Examples ??= []).Add(ExampleOf(content));
                    break;
                case "seealso":
                    (doc.SeeAlso ??= []).Add(InlineElement(node));
                    break;
                case "inheritdoc":
                    p.Inherits = true;
                    p.InheritFrom = CrefSymbol(node);
                    break;
                case "para":
                    loose.Add(node);
                    break;
                default:
                    (doc.Tags ??= []).Add(new Tag { Name = name, Text = Inline(content) });
                    break;
            }
        }
        if (!p.HasSummary && loose.Any(n => n is not XmlTextSyntax t || t.TextTokens.Any(k => k.ValueText.Trim().Length > 0)))
        {
            p.HasSummary = true;
            summary.AddRange(Blocks(loose));
        }
        doc.Description = [.. summary, .. remarks];
        doc.Summary = FirstSentence(summary.FirstOrDefault(b => b.Type == "paragraph")?.Text ?? "");
        return p;
    }

    /// <summary>Returns the first sentence of inline text.</summary>
    /// <param name="text">Inline text, perhaps over several lines.</param>
    public static string FirstSentence(string text)
    {
        text = Space().Replace(text, " ").Trim();
        foreach (Match m in SentenceEnd().Matches(text))
        {
            var before = text[..m.Index];
            if (Abbreviation().IsMatch(before) || before.Count(c => c == '`') % 2 == 1 || before.Count(c => c == '[') > before.Count(c => c == ']'))
            {
                continue;
            }
            return text[..(m.Index + 1)];
        }
        return text;
    }

    /// <summary>Escapes the characters that the inline subset treats as markup.</summary>
    /// <param name="text">Plain text.</param>
    public static string Escape(string text)
    {
        var sb = new StringBuilder(text.Length);
        foreach (var c in text)
        {
            if (c is '\\' or '`' or '*' or '[' or ']')
            {
                sb.Append('\\');
            }
            sb.Append(c);
        }
        return sb.ToString();
    }

    /// <summary>Writes text as one code span of the inline subset.</summary>
    /// <param name="text">The code.</param>
    public static string CodeSpan(string text) => "`" + text.Replace("\\", "\\\\").Replace("`", "\\`") + "`";

    /// <summary>Returns the local name of an element, or null for text and other nodes.</summary>
    /// <param name="node">A node of the comment.</param>
    private static string? ElementName(XmlNodeSyntax node) => node switch
    {
        XmlElementSyntax e => e.StartTag.Name.LocalName.ValueText,
        XmlEmptyElementSyntax e => e.Name.LocalName.ValueText,
        _ => null,
    };

    /// <summary>Returns the content of an element; an empty element has none.</summary>
    /// <param name="node">An element.</param>
    private static IEnumerable<XmlNodeSyntax> Content(XmlNodeSyntax node) => node is XmlElementSyntax e ? e.Content : [];

    /// <summary>Returns the attributes of an element.</summary>
    /// <param name="node">An element.</param>
    private static SyntaxList<XmlAttributeSyntax> Attributes(XmlNodeSyntax node) => node switch
    {
        XmlElementSyntax e => e.StartTag.Attributes,
        XmlEmptyElementSyntax e => e.Attributes,
        _ => default,
    };

    /// <summary>Returns the value of a plain or name attribute, or null.</summary>
    /// <param name="node">An element.</param>
    /// <param name="name">The attribute's name.</param>
    private static string? Attr(XmlNodeSyntax node, string name)
    {
        foreach (var a in Attributes(node))
        {
            if (a.Name.LocalName.ValueText != name)
            {
                continue;
            }
            return a switch
            {
                XmlNameAttributeSyntax n => n.Identifier.Identifier.ValueText,
                XmlTextAttributeSyntax t => string.Concat(t.TextTokens.Select(k => k.ValueText)),
                XmlCrefAttributeSyntax c => c.Cref.ToString(),
                _ => null,
            };
        }
        return null;
    }

    /// <summary>Returns the <c>cref</c> attribute of an element, or null.</summary>
    /// <param name="node">An element.</param>
    private static CrefSyntax? Cref(XmlNodeSyntax node) =>
        Attributes(node).OfType<XmlCrefAttributeSyntax>().Select(c => c.Cref).FirstOrDefault();

    /// <summary>Binds the <c>cref</c> of an element to a symbol, or returns null.</summary>
    /// <param name="node">An element.</param>
    private ISymbol? CrefSymbol(XmlNodeSyntax node)
    {
        if (Cref(node) is not { } cref)
        {
            return null;
        }
        var info = model.GetSymbolInfo(cref);
        return info.Symbol ?? (info.CandidateSymbols.Length > 0 ? info.CandidateSymbols[0] : null);
    }

    /// <summary>Returns the label of a <c>cref</c>: the name as written, without a parameter list or <c>T:</c> prefix.</summary>
    /// <param name="node">An element.</param>
    private static string? CrefLabel(XmlNodeSyntax node)
    {
        if (Cref(node) is not { } cref)
        {
            return null;
        }
        var text = cref.ToString();
        var paren = text.IndexOf('(');
        if (paren > 0)
        {
            text = text[..paren];
        }
        if (text.Length > 2 && text[1] == ':')
        {
            text = text[2..];
        }
        return text.Replace('{', '<').Replace('}', '>');
    }

    /// <summary>Turns the nodes of a section into blocks: paragraphs, code and lists.</summary>
    /// <param name="nodes">The section's content.</param>
    private List<Block> Blocks(IEnumerable<XmlNodeSyntax> nodes)
    {
        var blocks = new List<Block>();
        var para = new StringBuilder();
        void Flush()
        {
            foreach (var part in BlankLine().Split(para.ToString()))
            {
                var t = Space().Replace(part, " ").Trim();
                if (t.Length > 0)
                {
                    blocks.Add(new Block { Type = "paragraph", Text = t });
                }
            }
            para.Clear();
        }
        foreach (var node in nodes)
        {
            switch (ElementName(node))
            {
                case "para":
                    Flush();
                    blocks.AddRange(Blocks(Content(node)));
                    break;
                case "code":
                    Flush();
                    blocks.Add(new Block { Type = "code", Code = CodeText(Content(node)), Language = "csharp" });
                    break;
                case "list":
                    Flush();
                    blocks.Add(ListOf(node));
                    break;
                case "br":
                    para.Append('\n');
                    break;
                case null when node is XmlTextSyntax t:
                    para.Append(TextOf(t, escape: true));
                    break;
                case null:
                    break;
                default:
                    para.Append(InlineElement(node));
                    break;
            }
        }
        Flush();
        return blocks;
    }

    /// <summary>Turns a <c>list</c> element into a list block; a table's rows become items "term: description".</summary>
    /// <param name="node">The list element.</param>
    private Block ListOf(XmlNodeSyntax node)
    {
        var ordered = Attr(node, "type") == "number";
        var items = new List<string>();
        foreach (var item in Content(node).Where(n => ElementName(n) == "item"))
        {
            var parts = Content(item).ToList();
            var term = parts.FirstOrDefault(n => ElementName(n) == "term");
            var desc = parts.FirstOrDefault(n => ElementName(n) == "description");
            string text;
            if (term is not null && desc is not null)
            {
                text = Inline(Content(term)) + ": " + Inline(Content(desc));
            }
            else if (desc is not null)
            {
                text = Inline(Content(desc));
            }
            else if (term is not null)
            {
                text = Inline(Content(term));
            }
            else
            {
                text = Inline(parts);
            }
            items.Add(text);
        }
        return new Block { Type = "list", Ordered = ordered, Items = items };
    }

    /// <summary>Turns an <c>example</c> into a title and code: the text before the code is the title.</summary>
    /// <param name="content">The example's content.</param>
    private Example ExampleOf(IEnumerable<XmlNodeSyntax> content)
    {
        var nodes = content.ToList();
        var code = nodes.Where(n => ElementName(n) == "code").ToList();
        if (code.Count == 0)
        {
            return new Example { Code = CodeText(nodes), Language = "csharp" };
        }
        var title = Inline(nodes.Where(n => ElementName(n) != "code"));
        return new Example
        {
            Title = title.Length > 0 ? title : null,
            Code = string.Join("\n\n", code.Select(c => CodeText(Content(c)))),
            Language = "csharp",
        };
    }

    /// <summary>Returns the text of code as written: lines kept, common indent and blank edges removed.</summary>
    /// <param name="nodes">The code's content.</param>
    private static string CodeText(IEnumerable<XmlNodeSyntax> nodes)
    {
        var sb = new StringBuilder();
        foreach (var n in nodes)
        {
            switch (n)
            {
                case XmlTextSyntax t:
                    sb.Append(TextOf(t, escape: false));
                    break;
                case XmlCDataSectionSyntax c:
                    sb.Append(string.Concat(c.TextTokens.Select(k => k.IsKind(SyntaxKind.XmlTextLiteralNewLineToken) ? "\n" : k.ValueText)));
                    break;
                default:
                    sb.Append(n.ToString());
                    break;
            }
        }
        var lines = sb.ToString().Split('\n').Select(l => l.TrimEnd()).ToList();
        while (lines.Count > 0 && lines[0].Length == 0)
        {
            lines.RemoveAt(0);
        }
        while (lines.Count > 0 && lines[^1].Length == 0)
        {
            lines.RemoveAt(lines.Count - 1);
        }
        var indent = lines.Where(l => l.Length > 0).Select(l => l.Length - l.TrimStart(' ').Length).DefaultIfEmpty(0).Min();
        return string.Join("\n", lines.Select(l => l.Length >= indent ? l[indent..] : l));
    }

    /// <summary>Returns the text of a text node, with a new line for each line break.</summary>
    /// <param name="t">The text node.</param>
    /// <param name="escape">Whether to escape the inline subset's markup.</param>
    private static string TextOf(XmlTextSyntax t, bool escape)
    {
        var sb = new StringBuilder();
        foreach (var k in t.TextTokens)
        {
            if (k.IsKind(SyntaxKind.XmlTextLiteralNewLineToken))
            {
                sb.Append('\n');
            }
            else
            {
                sb.Append(escape ? Escape(k.ValueText) : k.ValueText);
            }
        }
        return sb.ToString();
    }

    /// <summary>Turns nodes into one line of inline text.</summary>
    /// <param name="nodes">Text and inline elements.</param>
    private string Inline(IEnumerable<XmlNodeSyntax> nodes)
    {
        var sb = new StringBuilder();
        foreach (var node in nodes)
        {
            if (node is XmlTextSyntax t)
            {
                sb.Append(TextOf(t, escape: true));
            }
            else if (ElementName(node) is "code")
            {
                sb.Append(' ').Append(CodeSpan(Space().Replace(CodeText(Content(node)), " ").Trim())).Append(' ');
            }
            else if (ElementName(node) is "para" or "br")
            {
                sb.Append(' ').Append(Inline(Content(node))).Append(' ');
            }
            else if (ElementName(node) is not null)
            {
                sb.Append(InlineElement(node));
            }
        }
        return Space().Replace(sb.ToString(), " ").Trim();
    }

    /// <summary>Turns one inline element into inline text: code, a link, emphasis, or its content.</summary>
    /// <param name="node">The element.</param>
    private string InlineElement(XmlNodeSyntax node)
    {
        var content = Content(node).ToList();
        switch (ElementName(node))
        {
            case "c":
                return CodeSpan(Space().Replace(CodeText(content), " ").Trim());
            case "paramref" or "typeparamref":
                return CodeSpan(Attr(node, "name") ?? "");
            case "b" or "strong":
                return "**" + Inline(content) + "**";
            case "i" or "em":
                return "*" + Inline(content) + "*";
            case "a":
                return Link(Inline(content), Attr(node, "href"));
            case "see" or "seealso":
                if (Attr(node, "langword") is { } word)
                {
                    return CodeSpan(word);
                }
                if (Attr(node, "href") is { } href)
                {
                    return Link(content.Count > 0 ? Inline(content) : Escape(href), href);
                }
                var label = content.Count > 0 ? Inline(content) : null;
                var target = CrefSymbol(node);
                var id = target is null ? null : idOf(target);
                var name = CrefLabel(node) ?? "";
                if (id is null)
                {
                    return label ?? CodeSpan(name);
                }
                return "[" + (label ?? Escape(name)) + "](sym:" + id + ")";
            default:
                return Inline(content);
        }
    }

    /// <summary>Writes a web link, or only its label when the address is not a web address.</summary>
    /// <param name="label">The label, as inline text.</param>
    /// <param name="href">The address.</param>
    private static string Link(string label, string? href) =>
        href is not null && (href.StartsWith("https://", StringComparison.Ordinal) || href.StartsWith("http://", StringComparison.Ordinal)) && !href.Contains(')')
            ? "[" + (label.Length > 0 ? label : Escape(href)) + "](" + href + ")"
            : label;
}
