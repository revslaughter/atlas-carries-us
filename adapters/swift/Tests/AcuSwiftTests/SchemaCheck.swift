// Checks a JSON value against the project's JSON Schema, without a package.
// It knows the keywords that schema/atlas.schema.json uses: $ref, type,
// required, properties, additionalProperties, items, enum, const, oneOf,
// minLength, minimum, maximum and pattern.

import Foundation

@testable import AcuSwift

/// Reports whether a value has the JSON type `name`.
func hasType(_ value: JSON, _ name: String) -> Bool {
  switch (name, value) {
  case ("object", .object), ("array", .array), ("string", .string), ("boolean", .bool), ("null", .null): return true
  case ("integer", .int), ("number", .int), ("number", .double): return true
  default: return false
  }
}

/// Returns one message per rule of the schema that the value breaks.
func validate(_ value: JSON, _ schema: JSON, root: JSON, path: String = "$") -> [String] {
  if let ref = schema["$ref"]?.string {
    let name = String(ref.dropFirst("#/$defs/".count))
    return validate(value, root["$defs"]![name]!, root: root, path: path)
  }
  var errors: [String] = []
  if let type = schema["type"] {
    let names = type.array?.compactMap(\.string) ?? [type.string ?? ""]
    if !names.contains(where: { hasType(value, $0) }) { return ["\(path): wants \(names), holds \(value.pretty())"] }
  }
  if let c = schema["const"], c != value { errors.append("\(path): wants \(c.pretty())") }
  if let e = schema["enum"]?.array, !e.contains(value) { errors.append("\(path): \(value.pretty()) is not one of the enum") }
  if let choices = schema["oneOf"]?.array {
    let passing = choices.filter { validate(value, $0, root: root, path: path).isEmpty }
    if passing.count != 1 { errors.append("\(path): matches \(passing.count) of the oneOf choices") }
  }
  if case let .string(s) = value {
    if let m = schema["minLength"]?.int, s.count < m { errors.append("\(path): shorter than \(m)") }
    if let p = schema["pattern"]?.string, s.range(of: p, options: .regularExpression) == nil {
      errors.append("\(path): \(s) does not match \(p)")
    }
  }
  if let n = value.double {
    if let m = schema["minimum"], let mv = m.double, n < mv { errors.append("\(path): below \(mv)") }
    if let m = schema["maximum"], let mv = m.double, n > mv { errors.append("\(path): above \(mv)") }
  }
  if case let .object(pairs) = value {
    for key in schema["required"]?.array?.compactMap(\.string) ?? [] where !pairs.contains(where: { $0.0 == key }) {
      errors.append("\(path): lacks \(key)")
    }
    let props = schema["properties"]
    for (key, item) in pairs {
      if let p = props?[key] {
        errors += validate(item, p, root: root, path: "\(path).\(key)")
      } else if let extra = schema["additionalProperties"] {
        if extra == .bool(false) {
          errors.append("\(path): holds the unknown field \(key)")
        } else if case .object = extra {
          errors += validate(item, extra, root: root, path: "\(path).\(key)")
        }
      }
    }
  }
  if case let .array(items) = value, let each = schema["items"] {
    for (i, item) in items.enumerated() { errors += validate(item, each, root: root, path: "\(path)[\(i)]") }
  }
  return errors
}
