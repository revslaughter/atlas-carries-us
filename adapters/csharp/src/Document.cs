// The data format that the adapter writes (schema/atlas.schema.json), as
// C# types, and the writer that turns a document into JSON text.

using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Acu.Adapter.CSharp;

/// <summary>Holds one Atlas Carries Us document: the facts that the adapter found.</summary>
public sealed class Document
{
    /// <summary>The data format's version, always 1.</summary>
    public int Version { get; set; } = 1;

    /// <summary>The run: tool, adapter, languages and notes.</summary>
    public Meta Meta { get; set; } = new();

    /// <summary>Projects, namespaces and files.</summary>
    public List<Container> Containers { get; set; } = [];

    /// <summary>Types and their members.</summary>
    public List<Symbol> Symbols { get; set; } = [];

    /// <summary>Uses between symbols, and between units.</summary>
    public List<Edge> Edges { get; set; } = [];

    /// <summary>HTTP routes and programs; null when no plugin found any.</summary>
    public List<EntryPoint>? EntryPoints { get; set; }

    /// <summary>The tests that use each symbol, by the symbol's ID; null when none.</summary>
    public SortedDictionary<string, List<TestUse>>? Tests { get; set; }
}

/// <summary>Describes the run that wrote a document.</summary>
public sealed class Meta
{
    /// <summary>The data format's version, always 1.</summary>
    public int SchemaVersion { get; set; } = 1;

    /// <summary>The program that wrote the document.</summary>
    public Tool Tool { get; set; } = new();

    /// <summary>The time of the run, RFC 3339 in UTC.</summary>
    public string Generated { get; set; } = "";

    /// <summary>The language tags present: <c>cs</c>.</summary>
    public List<string> Languages { get; set; } = [];

    /// <summary>One entry for this adapter's run.</summary>
    public List<AdapterRun> Adapters { get; set; } = [];
}

/// <summary>Names a program and its version.</summary>
public sealed class Tool
{
    /// <summary>The program's name.</summary>
    public string Name { get; set; } = "";

    /// <summary>The program's version.</summary>
    public string Version { get; set; } = "";
}

/// <summary>Describes one adapter run: its name, the folder it read and the limits it met.</summary>
public sealed class AdapterRun
{
    /// <summary>The adapter's name, <c>csharp</c>.</summary>
    public string Name { get; set; } = "";

    /// <summary>The adapter's version.</summary>
    public string Version { get; set; } = "";

    /// <summary>The language tag, <c>cs</c>.</summary>
    public string Language { get; set; } = "";

    /// <summary>The folder the adapter read, relative to the repository root.</summary>
    public string? Root { get; set; }

    /// <summary>The limits of the run, in plain words.</summary>
    public List<string>? Notes { get; set; }
}

/// <summary>Describes a project, a namespace or a file.</summary>
public sealed class Container
{
    /// <summary>The container's ID, such as <c>cs:ns:Lending/Lending.Store</c>.</summary>
    public string Id { get; set; } = "";

    /// <summary>The neutral kind: <c>package</c>, <c>namespace</c> or <c>file</c>.</summary>
    public string Kind { get; set; } = "";

    /// <summary>The C# word, such as "project" or "namespace".</summary>
    public string LanguageKind { get; set; } = "";

    /// <summary>The name to show.</summary>
    public string Name { get; set; } = "";

    /// <summary>The path relative to the repository root.</summary>
    public string? Path { get; set; }

    /// <summary>The enclosing container.</summary>
    public string? Parent { get; set; }

    /// <summary>The language tag, <c>cs</c>.</summary>
    public string? Language { get; set; }

    /// <summary>True for a namespace, which the overview draws as a box.</summary>
    public bool? Unit { get; set; }

    /// <summary>The container's docs, from a project's <c>Description</c>.</summary>
    public Doc? Doc { get; set; }

    /// <summary>Outside namespaces that the unit's files name in <c>using</c> directives.</summary>
    public List<string>? ExternalImports { get; set; }
}

/// <summary>Describes one declared thing: a type or a member.</summary>
public sealed class Symbol
{
    /// <summary>The symbol's ID, such as <c>cs:Lending#Library.Borrow</c>.</summary>
    public string Id { get; set; } = "";

    /// <summary>The neutral kind, such as <c>class</c> or <c>method</c>.</summary>
    public string Kind { get; set; } = "";

    /// <summary>The C# word, such as "record" or "extension method".</summary>
    public string LanguageKind { get; set; } = "";

    /// <summary>The declared name.</summary>
    public string Name { get; set; } = "";

    /// <summary>The owning symbol, or the file or namespace of a type.</summary>
    public string Parent { get; set; } = "";

    /// <summary>The language tag, <c>cs</c>.</summary>
    public string? Language { get; set; }

    /// <summary>True when code outside the namespace may use it.</summary>
    public bool Exported { get; set; }

    /// <summary>Where the declaration sits.</summary>
    public Location Location { get; set; } = new();

    /// <summary>The XML documentation comment, normalised.</summary>
    public Doc? Doc { get; set; }

    /// <summary>The type parameters as written, such as <c>&lt;T&gt;</c>.</summary>
    public string? TypeParams { get; set; }

    /// <summary>The parameters and result of a callable.</summary>
    public Signature? Signature { get; set; }

    /// <summary>The declared type of a field, property, event or constant.</summary>
    public TypeText? Type { get; set; }

    /// <summary>The value of a constant or enum member, cut to 80 characters.</summary>
    public string? Value { get; set; }

    /// <summary>Words such as <c>public</c>, <c>static</c> and <c>async</c>, sorted.</summary>
    public List<string>? Modifiers { get; set; }

    /// <summary>The attributes, as written.</summary>
    public List<string>? Annotations { get; set; }

    /// <summary>Outside base types and interfaces, as written.</summary>
    public List<string>? Satisfies { get; set; }
}

/// <summary>Points at lines of a file.</summary>
public sealed class Location
{
    /// <summary>The file's path relative to the repository root.</summary>
    public string Path { get; set; } = "";

    /// <summary>The first line, from 1.</summary>
    public int Line { get; set; }

    /// <summary>The last line, when known.</summary>
    public int? EndLine { get; set; }
}

/// <summary>Holds a callable's parameters and results.</summary>
public sealed class Signature
{
    /// <summary>The type parameters as written.</summary>
    public string? TypeParams { get; set; }

    /// <summary>The parameters in order.</summary>
    public List<Param> Params { get; set; } = [];

    /// <summary>The result, or none for <c>void</c> and constructors.</summary>
    public List<Param> Results { get; set; } = [];

    /// <summary>The declaration's header as written, on one line.</summary>
    public string? Text { get; set; }
}

/// <summary>Describes one parameter or result.</summary>
public sealed class Param
{
    /// <summary>The parameter's name; a result has none.</summary>
    public string? Name { get; set; }

    /// <summary>The type as a reader sees it.</summary>
    public string Type { get; set; } = "";

    /// <summary>The IDs of the project's types that the type names.</summary>
    public List<string>? Refs { get; set; }

    /// <summary>True when the caller may leave the parameter out.</summary>
    public bool? Optional { get; set; }

    /// <summary>True for a <c>params</c> parameter.</summary>
    public bool? Rest { get; set; }

    /// <summary>The default value, as written.</summary>
    public string? Default { get; set; }
}

/// <summary>Holds a type as text, with the project's types that it names.</summary>
public sealed class TypeText
{
    /// <summary>The type as a reader sees it.</summary>
    public string Text { get; set; } = "";

    /// <summary>The IDs of the project's types that the text names.</summary>
    public List<string>? Refs { get; set; }
}

/// <summary>Records one use: from the user to the thing used.</summary>
public sealed class Edge
{
    /// <summary>The user.</summary>
    public string From { get; set; } = "";

    /// <summary>The thing used.</summary>
    public string To { get; set; } = "";

    /// <summary>The kind of use, such as <c>calls</c>.</summary>
    public string Kind { get; set; } = "";

    /// <summary><c>exact</c> when Roslyn bound the use, else <c>heuristic</c>.</summary>
    public string Confidence { get; set; } = "exact";

    /// <summary>The first line of the use, in the file of <see cref="From"/>.</summary>
    public int? Line { get; set; }

    /// <summary>How many places make the same use, when more than one.</summary>
    public int? Count { get; set; }
}

/// <summary>Describes one way into the code: an HTTP route or a program.</summary>
public sealed class EntryPoint
{
    /// <summary>The entry point's ID, such as <c>http:GET /api/books</c>.</summary>
    public string Id { get; set; } = "";

    /// <summary><c>http</c> or <c>cli</c>.</summary>
    public string Kind { get; set; } = "";

    /// <summary>The name to show, such as <c>GET /api/books</c>.</summary>
    public string Name { get; set; } = "";

    /// <summary>The HTTP method.</summary>
    public string? Method { get; set; }

    /// <summary>The HTTP path.</summary>
    public string? Path { get; set; }

    /// <summary>The method that serves it, or the registering one for an inline handler.</summary>
    public string Handler { get; set; } = "";

    /// <summary>True when the handler sits inline in the registering code.</summary>
    public bool? Inline { get; set; }

    /// <summary>The handler, when it lives outside the code base.</summary>
    public string? ExternalHandler { get; set; }

    /// <summary>The method that registers it.</summary>
    public string? Registrar { get; set; }

    /// <summary>Where the registration happens.</summary>
    public Location RegisteredAt { get; set; } = new();

    /// <summary>The plugin that found it.</summary>
    public string Plugin { get; set; } = "";
}

/// <summary>Names one test that uses a symbol.</summary>
public sealed class TestUse
{
    /// <summary>The test's full name, as <c>dotnet test</c> writes it.</summary>
    public string Name { get; set; } = "";

    /// <summary>Where the test method sits.</summary>
    public Location Location { get; set; } = new();
}

/// <summary>Holds a doc comment, as written and in the normal form.</summary>
public sealed class Doc
{
    /// <summary>The comment as written, without the comment markers.</summary>
    public string Raw { get; set; } = "";

    /// <summary>The comment's format: <c>xmldoc</c>, or <c>plain</c> for a project's description.</summary>
    public string Format { get; set; } = "xmldoc";

    /// <summary>The first sentence, in the inline subset.</summary>
    public string Summary { get; set; } = "";

    /// <summary>The blocks of the description.</summary>
    public List<Block> Description { get; set; } = [];

    /// <summary>The text of each parameter, by name.</summary>
    public SortedDictionary<string, string>? Params { get; set; }

    /// <summary>The text of each type parameter, by name.</summary>
    public SortedDictionary<string, string>? TypeParams { get; set; }

    /// <summary>The text about the result.</summary>
    public string? Returns { get; set; }

    /// <summary>The exceptions that the code throws.</summary>
    public List<Throw>? Throws { get; set; }

    /// <summary>The examples.</summary>
    public List<Example>? Examples { get; set; }

    /// <summary>The links of <c>seealso</c>.</summary>
    public List<string>? SeeAlso { get; set; }

    /// <summary>Present when the code carries <c>[Obsolete]</c>; holds its message.</summary>
    public string? Deprecated { get; set; }

    /// <summary>Other tags, such as where an inherited doc comes from.</summary>
    public List<Tag>? Tags { get; set; }
}

/// <summary>Holds one block of a doc's description: a paragraph, list or code.</summary>
public sealed class Block
{
    /// <summary><c>paragraph</c>, <c>heading</c>, <c>list</c>, <c>code</c> or <c>quote</c>.</summary>
    public string Type { get; set; } = "";

    /// <summary>The text of a paragraph, heading or quote.</summary>
    public string? Text { get; set; }

    /// <summary>The level of a heading.</summary>
    public int? Level { get; set; }

    /// <summary>True for a numbered list.</summary>
    public bool? Ordered { get; set; }

    /// <summary>The items of a list.</summary>
    public List<string>? Items { get; set; }

    /// <summary>The code of a code block.</summary>
    public string? Code { get; set; }

    /// <summary>The language of a code block.</summary>
    public string? Language { get; set; }
}

/// <summary>Names one exception and when the code throws it.</summary>
public sealed class Throw
{
    /// <summary>The exception's type.</summary>
    public string? Type { get; set; }

    /// <summary>When the code throws it.</summary>
    public string Text { get; set; } = "";
}

/// <summary>Holds one example: a title and its code.</summary>
public sealed class Example
{
    /// <summary>The text before the code.</summary>
    public string? Title { get; set; }

    /// <summary>The code.</summary>
    public string Code { get; set; } = "";

    /// <summary>The code's language.</summary>
    public string? Language { get; set; }
}

/// <summary>Holds one other doc tag.</summary>
public sealed class Tag
{
    /// <summary>The tag's name.</summary>
    public string Name { get; set; } = "";

    /// <summary>The tag's text.</summary>
    public string Text { get; set; } = "";
}

/// <summary>Writes a document as JSON text.</summary>
public static class Output
{
    /// <summary>The writer's settings: camel case, no nulls, two-space indent, LF line ends.</summary>
    public static readonly JsonSerializerOptions Options = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        WriteIndented = true,
        NewLine = "\n",
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    /// <summary>Returns the document as JSON text that ends with a new line.</summary>
    /// <param name="doc">The document to write.</param>
    public static string Write(Document doc) => JsonSerializer.Serialize(doc, Options) + "\n";
}
