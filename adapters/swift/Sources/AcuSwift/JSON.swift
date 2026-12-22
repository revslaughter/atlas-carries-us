// A JSON value that keeps the order of its keys, and a writer that prints it
// the same way on every run, so that a golden file can compare the bytes.

import Foundation

/// Holds one JSON value. Objects keep their keys in the order that the
/// adapter adds them.
public indirect enum JSON: Equatable {
  /// The JSON null.
  case null
  /// A boolean.
  case bool(Bool)
  /// A whole number.
  case int(Int)
  /// A number with a fraction.
  case double(Double)
  /// A string.
  case string(String)
  /// A list.
  case array([JSON])
  /// An object, as key and value pairs in order.
  case object([(String, JSON)])

  /// Compares two values; objects compare key by key, in order.
  public static func == (lhs: JSON, rhs: JSON) -> Bool {
    switch (lhs, rhs) {
    case (.null, .null): return true
    case let (.bool(a), .bool(b)): return a == b
    case let (.int(a), .int(b)): return a == b
    case let (.double(a), .double(b)): return a == b
    case let (.string(a), .string(b)): return a == b
    case let (.array(a), .array(b)): return a == b
    case let (.object(a), .object(b)):
      return a.count == b.count && zip(a, b).allSatisfy { $0.0 == $1.0 && $0.1 == $1.1 }
    default: return false
    }
  }

  /// Returns the value under a key of an object, or nil.
  public subscript(key: String) -> JSON? {
    if case let .object(pairs) = self {
      return pairs.first { $0.0 == key }?.1
    }
    return nil
  }

  /// Returns the string, or nil when the value holds none.
  public var string: String? {
    if case let .string(s) = self { return s }
    return nil
  }

  /// Returns the list, or nil when the value holds none.
  public var array: [JSON]? {
    if case let .array(a) = self { return a }
    return nil
  }

  /// Returns the key and value pairs, or nil when the value holds no object.
  public var object: [(String, JSON)]? {
    if case let .object(o) = self { return o }
    return nil
  }

  /// Returns the boolean, or nil when the value holds none.
  public var bool: Bool? {
    if case let .bool(b) = self { return b }
    return nil
  }

  /// Returns the number as an integer, or nil when the value holds none.
  public var int: Int? {
    switch self {
    case let .int(i): return i
    case let .double(d) where d == d.rounded(): return Int(d)
    default: return nil
    }
  }

  /// Returns the number as a double, or nil when the value holds none.
  public var double: Double? {
    switch self {
    case let .int(i): return Double(i)
    case let .double(d): return d
    default: return nil
    }
  }

  /// Converts a value that JSONSerialization read into a JSON value. Keys of
  /// objects come out sorted, since Foundation keeps no order.
  public static func from(_ any: Any) -> JSON {
    switch any {
    case is NSNull: return .null
    case let s as String: return .string(s)
    case let n as NSNumber:
      // JSONSerialization makes a boolean as a number of the C type char.
      if n.objCType.pointee == CChar(UInt8(ascii: "c")) { return .bool(n.boolValue) }
      let d = n.doubleValue
      if d == d.rounded(), abs(d) < 1e15 { return .int(n.intValue) }
      return .double(d)
    case let a as [Any]: return .array(a.map(from))
    case let o as [String: Any]: return .object(o.keys.sorted().map { ($0, from(o[$0]!)) })
    default: return .null
    }
  }

  /// Parses JSON text.
  public static func parse(_ data: Data) throws -> JSON {
    from(try JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed]))
  }

  /// Writes the value with two-space indents and a final newline.
  public func pretty() -> String {
    var out = ""
    write(&out, indent: 0)
    out += "\n"
    return out
  }

  /// Appends the value to `out` at an indent level.
  private func write(_ out: inout String, indent: Int) {
    switch self {
    case .null: out += "null"
    case let .bool(b): out += b ? "true" : "false"
    case let .int(i): out += String(i)
    case let .double(d): out += String(d)
    case let .string(s): JSON.quote(s, into: &out)
    case let .array(items):
      if items.isEmpty {
        out += "[]"
        return
      }
      out += "[\n"
      for (i, item) in items.enumerated() {
        out += String(repeating: "  ", count: indent + 1)
        item.write(&out, indent: indent + 1)
        out += i + 1 < items.count ? ",\n" : "\n"
      }
      out += String(repeating: "  ", count: indent) + "]"
    case let .object(pairs):
      if pairs.isEmpty {
        out += "{}"
        return
      }
      out += "{\n"
      for (i, (key, value)) in pairs.enumerated() {
        out += String(repeating: "  ", count: indent + 1)
        JSON.quote(key, into: &out)
        out += ": "
        value.write(&out, indent: indent + 1)
        out += i + 1 < pairs.count ? ",\n" : "\n"
      }
      out += String(repeating: "  ", count: indent) + "}"
    }
  }

  /// Appends a string as a JSON string literal; it escapes only what JSON
  /// requires, and keeps other characters as they are.
  static func quote(_ s: String, into out: inout String) {
    out += "\""
    for u in s.unicodeScalars {
      switch u {
      case "\"": out += "\\\""
      case "\\": out += "\\\\"
      case "\n": out += "\\n"
      case "\r": out += "\\r"
      case "\t": out += "\\t"
      case "\u{08}": out += "\\b"
      case "\u{0C}": out += "\\f"
      default:
        if u.value < 0x20 {
          out += String(format: "\\u%04x", u.value)
        } else {
          out.unicodeScalars.append(u)
        }
      }
    }
    out += "\""
  }
}

/// Builds a JSON object one field at a time, and leaves out empty values.
struct ObjectBuilder {
  /// The fields so far, in order.
  private(set) var pairs: [(String, JSON)] = []

  /// Adds a field.
  mutating func set(_ key: String, _ value: JSON) {
    pairs.append((key, value))
  }

  /// Adds a string field, unless the string is nil.
  mutating func set(_ key: String, _ value: String?) {
    if let value { pairs.append((key, .string(value))) }
  }

  /// Adds a string field, unless the string is nil or empty.
  mutating func setNonEmpty(_ key: String, _ value: String?) {
    if let value, !value.isEmpty { pairs.append((key, .string(value))) }
  }

  /// Adds a list of strings, unless it is empty.
  mutating func set(_ key: String, strings: [String]) {
    if !strings.isEmpty { pairs.append((key, .array(strings.map(JSON.string)))) }
  }

  /// Adds a list, unless it is empty.
  mutating func set(_ key: String, array: [JSON]) {
    if !array.isEmpty { pairs.append((key, .array(array))) }
  }

  /// Adds a field, unless the value is nil.
  mutating func set(_ key: String, _ value: JSON?) {
    if let value { pairs.append((key, value)) }
  }

  /// Adds a true boolean, and leaves out a false one.
  mutating func flag(_ key: String, _ value: Bool) {
    if value { pairs.append((key, .bool(true))) }
  }

  /// Returns the object.
  var json: JSON { .object(pairs) }
}
