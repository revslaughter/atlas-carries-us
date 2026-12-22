// Runs the Swift adapter: protocol 1 on standard input, or flags by hand.

import Foundation

/// The help text that -help prints.
let usage = """
  Usage: \(adapterName) [flags]

  Reads a Swift package and writes an Atlas Carries Us document. Without
  --root, it reads a protocol-1 request from standard input.

  Flags:
    --root DIR          the package to read
    --repo-root DIR     the repository root; paths in the output start there (default: --root)
    --include GLOB      a glob of files to read (repeatable)
    --exclude GLOB      a glob of files to leave out (repeatable)
    --tests GLOB        a glob of more test files (repeatable)
    --plugin NAME       an entry-point plugin to run (repeatable)
    --skip-build        read the outputs of an earlier run instead of building
    --out FILE          write the document to this file instead of standard output

  Plugins: \(knownPlugins.joined(separator: ", ")).

  Limits:
  \(limits.enumerated().map { "  \($0.offset + 1). \($0.element)" }.joined(separator: "\n"))

  """

/// Writes one message to standard error, after the program's name.
func say(_ message: String) {
  FileHandle.standardError.write(Data("\(adapterName): \(message)\n".utf8))
}

/// Runs the adapter with the program's arguments and returns the exit code.
public func runAdapter(arguments: [String]) -> Int32 {
  var json: JSON
  var out: String?
  if arguments.contains("-help") || arguments.contains("--help") || arguments.contains("-h") {
    FileHandle.standardError.write(Data(usage.utf8))
    return 0
  }
  if arguments.isEmpty {
    let data = FileHandle.standardInput.readDataToEndOfFile()
    do {
      json = try JSON.parse(data)
    } catch {
      say("standard input holds no JSON request (\(error.localizedDescription)); pipe a protocol-1 request, or pass --root")
      return 2
    }
  } else {
    var fields: [String: [String]] = [:]
    var skip = false
    var i = 0
    while i < arguments.count {
      let flag = arguments[i]
      if flag == "--skip-build" {
        skip = true
        i += 1
        continue
      }
      guard ["--root", "--repo-root", "--include", "--exclude", "--tests", "--plugin", "--out"].contains(flag), i + 1 < arguments.count
      else {
        say("the flag \(flag) is unknown or lacks its value; run \(adapterName) -help for the flags")
        return 2
      }
      fields[flag, default: []].append(arguments[i + 1])
      i += 2
    }
    guard let root = fields["--root"]?.last else {
      say("the flags name no --root; give the package to read")
      return 2
    }
    out = fields["--out"]?.last
    json = .object([
      ("protocol", .int(1)),
      ("root", .string(root)),
      ("repoRoot", .string(fields["--repo-root"]?.last ?? root)),
      ("include", .array((fields["--include"] ?? []).map(JSON.string))),
      ("exclude", .array((fields["--exclude"] ?? []).map(JSON.string))),
      ("tests", .array((fields["--tests"] ?? []).map(JSON.string))),
      ("options", .object(skip ? [("skipBuild", .bool(true))] : [])),
      ("entryPoints", .array((fields["--plugin"] ?? []).map { .object([("plugin", .string($0))]) })),
    ])
  }
  do {
    let request = try Request(json: json)
    var doc = try Extractor(request: request).run()
    if case var .object(pairs) = doc, let m = pairs.firstIndex(where: { $0.0 == "meta" }), case var .object(meta) = pairs[m].1,
      let g = meta.firstIndex(where: { $0.0 == "generated" })
    {
      let format = ISO8601DateFormatter()
      format.formatOptions = [.withInternetDateTime]
      meta[g].1 = .string(format.string(from: Date()))
      pairs[m].1 = .object(meta)
      doc = .object(pairs)
    }
    let text = doc.pretty()
    if let out {
      try text.write(toFile: out, atomically: true, encoding: .utf8)
    } else {
      FileHandle.standardOutput.write(Data(text.utf8))
    }
    return 0
  } catch {
    say("\(error)")
    return 1
  }
}

/// Builds the document for a request without the time of the run, for the
/// tests.
public func extractDocument(request json: JSON) throws -> JSON {
  try Extractor(request: try Request(json: json)).run()
}
