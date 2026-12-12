// Reads the index store that the compile writes: every occurrence of every
// symbol in the project's files, with its roles and relations.

import CIndexStore
import Foundation

/// Names the roles and kinds of the index store that the adapter reads.
/// The values come from the library's indexstore.h.
enum Role {
  /// The occurrence declares the symbol.
  static let declaration: UInt64 = 1 << 0
  /// The occurrence defines the symbol.
  static let definition: UInt64 = 1 << 1
  /// The occurrence refers to the symbol.
  static let reference: UInt64 = 1 << 2
  /// The occurrence reads the symbol's value.
  static let read: UInt64 = 1 << 3
  /// The occurrence writes the symbol's value.
  static let write: UInt64 = 1 << 4
  /// The occurrence calls the symbol.
  static let call: UInt64 = 1 << 5
  /// The occurrence dispatches at run time.
  static let dynamic: UInt64 = 1 << 6
  /// The compiler wrote the occurrence; it stands nowhere in the source.
  static let implicit: UInt64 = 1 << 8
  /// The related symbol holds the occurrence's symbol.
  static let childOf: UInt64 = 1 << 9
  /// The occurrence names a base of the related symbol.
  static let baseOf: UInt64 = 1 << 10
  /// The occurrence's symbol overrides the related symbol.
  static let overrideOf: UInt64 = 1 << 11
  /// The related symbol receives the call.
  static let receivedBy: UInt64 = 1 << 12
  /// The related symbol makes the call.
  static let calledBy: UInt64 = 1 << 13
  /// The related symbol extends the occurrence's symbol.
  static let extendedBy: UInt64 = 1 << 14
  /// The occurrence's symbol serves as an accessor of the related symbol.
  static let accessorOf: UInt64 = 1 << 15
  /// The related symbol's body holds the occurrence.
  static let containedBy: UInt64 = 1 << 16
}

/// Names the symbol kinds of the index store that the adapter reads.
enum IndexKind {
  /// A module.
  static let module: Int32 = 1
  /// An enum.
  static let `enum`: Int32 = 5
  /// A struct.
  static let `struct`: Int32 = 6
  /// A class.
  static let `class`: Int32 = 7
  /// A protocol.
  static let `protocol`: Int32 = 8
  /// An extension.
  static let `extension`: Int32 = 9
  /// A type alias.
  static let typeAlias: Int32 = 11
  /// A function at the top level.
  static let function: Int32 = 12
  /// A variable at the top level.
  static let variable: Int32 = 13
  /// An enum case.
  static let enumConstant: Int32 = 15
  /// An instance method.
  static let instanceMethod: Int32 = 16
  /// A class method.
  static let classMethod: Int32 = 17
  /// A static method.
  static let staticMethod: Int32 = 18
  /// An instance property.
  static let instanceProperty: Int32 = 19
  /// A class property.
  static let classProperty: Int32 = 20
  /// A static property.
  static let staticProperty: Int32 = 21
  /// An initializer.
  static let constructor: Int32 = 22
  /// A deinitializer.
  static let destructor: Int32 = 23
  /// A macro.
  static let macro: Int32 = 4
  /// The subkind of an accessor that reads a property.
  static let accessorGetter: Int32 = 3
  /// The subkind of an accessor that writes a property.
  static let accessorSetter: Int32 = 4
  /// The property bit of a symbol that the unit test marks as a test.
  static let unitTest: UInt64 = 1 << 3
  /// The property bit of a symbol that lives in a local scope.
  static let local: UInt64 = 1 << 7

  /// Reports whether a kind names a type.
  static func isType(_ kind: Int32) -> Bool {
    kind == `enum` || kind == `struct` || kind == `class` || kind == `protocol` || kind == typeAlias
  }

  /// Reports whether a kind names something that runs code.
  static func isCallable(_ kind: Int32) -> Bool {
    kind == function || kind == instanceMethod || kind == classMethod || kind == staticMethod
      || kind == constructor || kind == destructor
  }
}

/// Holds one symbol as an occurrence or a relation names it.
struct IndexSymbol: Hashable {
  /// The symbol's unified symbol resolution (USR).
  var usr: String
  /// The symbol's name.
  var name: String
  /// The index store's kind.
  var kind: Int32
  /// The index store's subkind.
  var subkind: Int32
  /// The index store's properties.
  var properties: UInt64
}

/// Holds one relation of an occurrence.
struct IndexRelation: Hashable {
  /// The related symbol.
  var symbol: IndexSymbol
  /// The relation's roles.
  var roles: UInt64
}

/// Holds one occurrence of a symbol in a file.
struct IndexOccurrence: Hashable {
  /// The symbol that occurs.
  var symbol: IndexSymbol
  /// The occurrence's roles.
  var roles: UInt64
  /// The line, counted from 1.
  var line: Int
  /// The column, counted from 1.
  var column: Int
  /// The occurrence's relations.
  var relations: [IndexRelation]

  /// Reports whether the occurrence carries every bit of a role.
  func has(_ role: UInt64) -> Bool { roles & role == role }

  /// Returns the related symbols whose relation carries a role.
  func related(_ role: UInt64) -> [IndexSymbol] {
    relations.filter { $0.roles & role != 0 }.map(\.symbol)
  }
}

/// Fails when the index store cannot be read.
struct IndexStoreError: Error, CustomStringConvertible {
  /// What went wrong.
  var description: String
}

/// Collects units while the C walk runs.
private final class UnitCollector {
  /// The units, as name, main file, module, system flag and time.
  var units: [(name: String, file: String, module: String, system: Bool, time: Double)] = []
}

/// Collects records while the C walk runs.
private final class RecordCollector {
  /// The records, as name and file.
  var records: [(name: String, file: String)] = []
}

/// Collects occurrences while the C walk runs.
private final class OccurrenceCollector {
  /// The occurrences, in the store's order.
  var occurrences: [IndexOccurrence] = []
}

/// Converts the C string with a length to a Swift string.
private func string(_ s: acu_str) -> String {
  guard let data = s.data, s.length > 0 else { return "" }
  return data.withMemoryRebound(to: UInt8.self, capacity: s.length) {
    String(decoding: UnsafeBufferPointer(start: $0, count: s.length), as: UTF8.self)
  }
}

/// Converts the C symbol to a Swift value.
private func symbol(_ s: acu_symbol) -> IndexSymbol {
  IndexSymbol(usr: string(s.usr), name: string(s.name), kind: s.kind, subkind: s.subkind, properties: s.properties)
}

/// Reads the occurrences of every file that `keep` accepts, from the store
/// at `store`, with the library at `library`. It returns them by the file's
/// absolute path. When two units cover one file, the newer one wins.
func readIndexStore(library: String, store: String, keep: (String) -> Bool) throws -> [String: [IndexOccurrence]] {
  var error = [CChar](repeating: 0, count: 1024)
  if acu_indexstore_open(library, store, &error, error.count) != 0 {
    let message = error.withUnsafeBufferPointer { String(cString: $0.baseAddress!) }
    throw IndexStoreError(description: message)
  }
  defer { acu_indexstore_close() }

  let units = UnitCollector()
  _ = acu_indexstore_units(Unmanaged.passUnretained(units).toOpaque()) { ctx, name, file, module, system, seconds, nanos in
    let units = Unmanaged<UnitCollector>.fromOpaque(ctx!).takeUnretainedValue()
    units.units.append((string(name), string(file), string(module), system != 0, Double(seconds) + Double(nanos) / 1e9))
  }
  var newest: [String: (name: String, time: Double)] = [:]
  for unit in units.units where !unit.system && !unit.file.isEmpty && keep(unit.file) {
    if let old = newest[unit.file], old.time > unit.time || (old.time == unit.time && old.name < unit.name) {
      continue
    }
    newest[unit.file] = (unit.name, unit.time)
  }

  var out: [String: [IndexOccurrence]] = [:]
  for file in newest.keys.sorted() {
    let records = RecordCollector()
    _ = acu_indexstore_unit_records(newest[file]!.name, Unmanaged.passUnretained(records).toOpaque()) { ctx, name, path in
      let records = Unmanaged<RecordCollector>.fromOpaque(ctx!).takeUnretainedValue()
      records.records.append((string(name), string(path)))
    }
    for record in records.records where record.file == file {
      let occs = OccurrenceCollector()
      _ = acu_indexstore_record_occurrences(record.name, Unmanaged.passUnretained(occs).toOpaque()) { ctx, occ in
        let occs = Unmanaged<OccurrenceCollector>.fromOpaque(ctx!).takeUnretainedValue()
        let o = occ!.pointee
        var relations: [IndexRelation] = []
        for i in 0..<o.relation_count {
          let r = o.relations[i]
          relations.append(IndexRelation(symbol: symbol(r.symbol), roles: r.roles))
        }
        occs.occurrences.append(
          IndexOccurrence(symbol: symbol(o.symbol), roles: o.roles, line: Int(o.line), column: Int(o.column), relations: relations))
      }
      out[file, default: []].append(contentsOf: occs.occurrences)
    }
  }
  return out
}
