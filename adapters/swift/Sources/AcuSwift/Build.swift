// Runs the Swift toolchain: it reads the package's description, compiles it
// once with symbol graphs and an index store, and finds the toolchain's
// libIndexStore. This is the one place where the adapter runs a program.

import Foundation

/// Fails with a message for people; the adapter prints it and stops.
struct AdapterError: Error, CustomStringConvertible {
  /// The message, without the program's name.
  var description: String
}

/// Holds what a finished program wrote and how it ended.
struct ProcessResult {
  /// The exit status.
  var status: Int32
  /// What it wrote to standard output.
  var stdout: String
  /// What it wrote to standard error.
  var stderr: String
}

/// Runs a program to its end and returns its output. `program` may name a
/// program on the PATH.
func runProcess(_ program: String, _ arguments: [String], in directory: String? = nil) throws -> ProcessResult {
  let process = Process()
  if program.contains("/") {
    process.executableURL = URL(fileURLWithPath: program)
    process.arguments = arguments
  } else {
    process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
    process.arguments = [program] + arguments
  }
  if let directory { process.currentDirectoryURL = URL(fileURLWithPath: directory) }
  let temp = FileManager.default.temporaryDirectory
  let outURL = temp.appendingPathComponent("acu-swift-\(UUID().uuidString).out")
  let errURL = temp.appendingPathComponent("acu-swift-\(UUID().uuidString).err")
  _ = FileManager.default.createFile(atPath: outURL.path, contents: nil)
  _ = FileManager.default.createFile(atPath: errURL.path, contents: nil)
  defer {
    try? FileManager.default.removeItem(at: outURL)
    try? FileManager.default.removeItem(at: errURL)
  }
  let out = try FileHandle(forWritingTo: outURL)
  let err = try FileHandle(forWritingTo: errURL)
  process.standardOutput = out
  process.standardError = err
  process.standardInput = FileHandle.nullDevice
  do {
    try process.run()
  } catch {
    throw AdapterError(
      description:
        "cannot start \(program) (\(error.localizedDescription)); install the Swift toolchain, or name its swift program in the option swift"
    )
  }
  process.waitUntilExit()
  try out.close()
  try err.close()
  let stdout = (try? String(contentsOf: outURL, encoding: .utf8)) ?? ""
  let stderr = (try? String(contentsOf: errURL, encoding: .utf8)) ?? ""
  return ProcessResult(status: process.terminationStatus, stdout: stdout, stderr: stderr)
}

/// Returns the last lines of a program's output, for a message.
func tail(_ text: String, lines: Int = 20) -> String {
  text.split(separator: "\n", omittingEmptySubsequences: true).suffix(lines).joined(separator: "\n")
}

/// Holds one target of the package, as `swift package describe` names it.
struct Target {
  /// The target's name in the package.
  var name: String
  /// The module's name: the target's name with each character that a
  /// Swift name cannot hold turned into `_`.
  var module: String
  /// The target's folder, relative to the package root.
  var path: String
  /// The kind: library, executable, test, macro, plugin and so on.
  var type: String
  /// The source files, relative to the target's folder.
  var sources: [String]
  /// True for a target of Swift code.
  var isSwift: Bool
}

/// Holds what `swift package describe` says about the package.
struct PackageInfo {
  /// The package's name.
  var name: String
  /// The targets of the root package.
  var targets: [Target]
}

/// Reads the package's description with `swift package describe`.
func describePackage(swift: String, root: String) throws -> PackageInfo {
  let result = try runProcess(swift, ["package", "--package-path", root, "describe", "--type", "json"])
  guard result.status == 0, let start = result.stdout.firstIndex(of: "{") else {
    throw AdapterError(
      description:
        "swift package describe failed in \(root):\n\(tail(result.stderr + result.stdout))\nCheck that the folder holds a Package.swift that this toolchain reads"
    )
  }
  let json = try JSON.parse(Data(result.stdout[start...].utf8))
  var targets: [Target] = []
  for t in json["targets"]?.array ?? [] {
    targets.append(
      Target(
        name: t["name"]?.string ?? "",
        module: t["c99name"]?.string ?? t["name"]?.string ?? "",
        path: t["path"]?.string ?? "",
        type: t["type"]?.string ?? "",
        sources: (t["sources"]?.array ?? []).compactMap(\.string),
        isSwift: t["module_type"]?.string == "SwiftTarget"))
  }
  targets.sort { $0.name < $1.name }
  return PackageInfo(name: json["name"]?.string ?? "package", targets: targets)
}

/// Compiles the package and its tests once, with symbol graphs and an index
/// store, into `scratch`. A target that this build leaves out, such as a
/// tool that only a plugin uses, builds on its own after it. It returns the
/// folder of the symbol graphs.
func buildPackage(swift: String, root: String, scratch: String, modules: [Target]) throws -> String {
  let graphs = scratch + "/symbolgraphs"
  try FileManager.default.createDirectory(atPath: graphs, withIntermediateDirectories: true)
  let flags = [
    "-emit-symbol-graph", "-emit-symbol-graph-dir", graphs,
    "-symbol-graph-minimum-access-level", "private", "-emit-extension-block-symbols",
  ]
  var arguments = ["build", "--package-path", root, "--scratch-path", scratch, "--enable-index-store"]
  for flag in flags {
    arguments += ["-Xswiftc", flag]
  }
  FileHandle.standardError.write(Data("\(adapterName): building \(root) with swift build, for symbol graphs and an index store\n".utf8))
  var runs = [arguments + ["--build-tests"]]
  var index = 0
  while index < runs.count {
    let result = try runProcess(swift, runs[index])
    guard result.status == 0 else {
      throw AdapterError(
        description:
          "swift build failed in \(root):\n\(tail(result.stdout + "\n" + result.stderr))\nFix the build, or map a package that this toolchain builds (see docs/adapters/swift.md, Limits)"
      )
    }
    if index == 0 {
      for target in modules where !FileManager.default.fileExists(atPath: graphs + "/" + target.module + ".symbols.json") {
        runs.append(arguments + ["--target", target.name])
      }
    }
    index += 1
  }
  return graphs
}

/// Finds the index store that a build wrote somewhere below `scratch`.
func findIndexStore(scratch: String) throws -> String {
  let fm = FileManager.default
  var found: [String] = []
  /// Walks the folders below `dir`, to a depth, and records each store.
  func walk(_ dir: String, depth: Int) {
    if fm.fileExists(atPath: dir + "/v5/units") {
      found.append(dir)
      return
    }
    guard depth > 0, let names = try? fm.contentsOfDirectory(atPath: dir) else { return }
    for name in names.sorted() where !name.hasPrefix(".") && name != "checkouts" && name != "repositories" {
      var isDir: ObjCBool = false
      let path = dir + "/" + name
      if fm.fileExists(atPath: path, isDirectory: &isDir), isDir.boolValue {
        walk(path, depth: depth - 1)
      }
    }
  }
  walk(scratch, depth: 6)
  guard let store = found.first else {
    throw AdapterError(
      description: "the build in \(scratch) wrote no index store; run without skipBuild, or with a toolchain that indexes while it builds")
  }
  return store
}

/// Finds libIndexStore beside the toolchain that `swift` belongs to.
func findIndexStoreLibrary(swift: String) throws -> String {
  let result = try runProcess(swift, ["-print-target-info"])
  let name = FileManager.default.fileExists(atPath: "/System/Library") ? "libIndexStore.dylib" : "libIndexStore.so"
  if result.status == 0, let json = try? JSON.parse(Data(result.stdout.utf8)),
    let resource = json["paths"]?["runtimeResourcePath"]?.string
  {
    // runtimeResourcePath names <toolchain>/usr/lib/swift.
    let lib = URL(fileURLWithPath: resource).deletingLastPathComponent().appendingPathComponent(name).path
    if FileManager.default.fileExists(atPath: lib) { return lib }
  }
  throw AdapterError(description: "cannot find \(name) beside the toolchain of \(swift); name it in the option indexStoreLibrary")
}
