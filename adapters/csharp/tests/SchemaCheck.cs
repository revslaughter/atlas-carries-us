// Checks a JSON value against the project's JSON Schema, without a package.
// It knows the keywords that schema/atlas.schema.json uses: $ref, type,
// required, properties, additionalProperties, items, enum, const, oneOf,
// minLength, minimum, maximum and pattern.

using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Acu.Adapter.CSharp.Tests;

/// <summary>Validates JSON values against a JSON Schema of the subset above.</summary>
/// <param name="root">The whole schema, for <c>$ref</c>.</param>
public sealed class SchemaCheck(JsonObject root)
{
    /// <summary>Returns one message per rule that the value breaks.</summary>
    /// <param name="value">The value; null stands for JSON null.</param>
    /// <param name="schema">The schema of the value.</param>
    /// <param name="path">Where the value sits, such as <c>$.symbols[3]</c>.</param>
    public List<string> Validate(JsonNode? value, JsonObject schema, string path = "$")
    {
        if (schema["$ref"] is JsonValue r)
        {
            var name = r.GetValue<string>();
            const string prefix = "#/$defs/";
            if (!name.StartsWith(prefix, StringComparison.Ordinal))
            {
                return [$"{path}: the schema's $ref {name} leaves #/$defs/"];
            }
            return Validate(value, root["$defs"]![name[prefix.Length..]]!.AsObject(), path);
        }
        var errors = new List<string>();
        if (schema["type"] is { } type)
        {
            var types = type is JsonArray a ? a.Select(t => t!.GetValue<string>()).ToList() : [type.GetValue<string>()];
            if (!types.Any(t => IsType(value, t)))
            {
                return [$"{path}: wants {string.Join(" or ", types)}, holds {KindOf(value)}"];
            }
        }
        if (schema["const"] is { } c && !JsonNode.DeepEquals(value, c))
        {
            errors.Add($"{path}: wants {c.ToJsonString()}");
        }
        if (schema["enum"] is JsonArray choices && !choices.Any(x => JsonNode.DeepEquals(value, x)))
        {
            errors.Add($"{path}: {value?.ToJsonString()} is not one of {choices.ToJsonString()}");
        }
        if (schema["oneOf"] is JsonArray oneOf)
        {
            var passing = oneOf.Count(s => Validate(value, s!.AsObject(), path).Count == 0);
            if (passing != 1)
            {
                errors.Add($"{path}: matches {passing} of the oneOf choices");
            }
        }
        if (value is JsonValue v && v.TryGetValue<string>(out var text))
        {
            if (schema["minLength"] is { } min && text.Length < min.GetValue<int>())
            {
                errors.Add($"{path}: shorter than {min}");
            }
            if (schema["pattern"] is { } pattern && !Regex.IsMatch(text, pattern.GetValue<string>()))
            {
                errors.Add($"{path}: does not match {pattern}");
            }
        }
        if (value is JsonValue n && IsType(n, "number"))
        {
            var d = n.GetValue<double>();
            if (schema["minimum"] is { } lo && d < lo.GetValue<double>())
            {
                errors.Add($"{path}: below {lo}");
            }
            if (schema["maximum"] is { } hi && d > hi.GetValue<double>())
            {
                errors.Add($"{path}: above {hi}");
            }
        }
        if (value is JsonObject obj)
        {
            foreach (var key in (schema["required"] as JsonArray ?? []).Select(k => k!.GetValue<string>()))
            {
                if (!obj.ContainsKey(key))
                {
                    errors.Add($"{path}: lacks {key}");
                }
            }
            var props = schema["properties"] as JsonObject;
            var extra = schema["additionalProperties"];
            foreach (var (key, item) in obj)
            {
                if (props is not null && props[key] is JsonObject ps)
                {
                    errors.AddRange(Validate(item, ps, $"{path}.{key}"));
                }
                else if (extra is JsonValue ev && ev.GetValue<bool>() == false)
                {
                    errors.Add($"{path}: holds the unknown field {key}");
                }
                else if (extra is JsonObject es)
                {
                    errors.AddRange(Validate(item, es, $"{path}.{key}"));
                }
            }
        }
        if (value is JsonArray arr && schema["items"] is JsonObject items)
        {
            for (var i = 0; i < arr.Count; i++)
            {
                errors.AddRange(Validate(arr[i], items, $"{path}[{i}]"));
            }
        }
        return errors;
    }

    /// <summary>Reports whether a value has a JSON type.</summary>
    /// <param name="value">The value.</param>
    /// <param name="type">The type's name in JSON Schema.</param>
    private static bool IsType(JsonNode? value, string type) => type switch
    {
        "null" => value is null,
        "object" => value is JsonObject,
        "array" => value is JsonArray,
        "string" => value is JsonValue s && s.GetValueKind() == System.Text.Json.JsonValueKind.String,
        "boolean" => value is JsonValue b && b.GetValueKind() is System.Text.Json.JsonValueKind.True or System.Text.Json.JsonValueKind.False,
        "number" => value is JsonValue n && n.GetValueKind() == System.Text.Json.JsonValueKind.Number,
        "integer" => value is JsonValue i && i.GetValueKind() == System.Text.Json.JsonValueKind.Number && Math.Floor(i.GetValue<double>()) == i.GetValue<double>(),
        _ => false,
    };

    /// <summary>Names the JSON type of a value, for a message.</summary>
    /// <param name="value">The value.</param>
    private static string KindOf(JsonNode? value) => value?.GetValueKind().ToString().ToLowerInvariant() ?? "null";
}
