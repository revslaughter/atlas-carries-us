// The outcome of an operation that may fail, without an exception.

namespace Lending;

/// <summary>Holds a value, or the reason why there is none.</summary>
/// <typeparam name="T">The type of the value.</typeparam>
/// <param name="Value">The value, when the operation worked.</param>
/// <param name="Error">The reason, when it failed.</param>
public readonly record struct Result<T>(T? Value, string? Error)
{
    /// <summary>Makes a result that holds a value.</summary>
    /// <param name="value">The value.</param>
    public static Result<T> Ok(T value) => new(value, null);

    /// <summary>Makes a result that holds a reason.</summary>
    /// <param name="error">The reason.</param>
    public static Result<T> Fail(string error) => new(default, error);
}
