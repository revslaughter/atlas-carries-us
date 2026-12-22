// The routes of the lendd server, and the handlers that need no controller.

import LendingCore
import Vapor

/// The library that the handlers read.
nonisolated(unsafe) var shared = Library(store: MemoryStore())

/// Registers every route of the server.
///
/// - Parameters:
///   - app: The application to register on.
///   - library: The library that the handlers use.
func routes(_ app: Application, library: Library) throws {
  shared = library
  app.get("health") { _ in
    Response(body: "ok")
  }
  let api = app.grouped("api")
  api.get("books", ":id", use: showBook)
  app.group("admin") { admin in
    admin.post("reset", use: reset)
  }
  try api.register(collection: LoanController(library: library))
}

/// Shows one book.
func showBook(_ req: Request) throws -> Response {
  let book = try shared.store.find(req.parameters["id"] ?? "")
  return Response(body: book.description)
}

/// Empties the store.
func reset(_ req: Request) throws -> Response {
  shared = Library(store: MemoryStore())
  return Response(body: "reset")
}

/// Registers the statistics route. A proxy in front of the server mounts
/// it under /v2, which no code here shows; the plugin's prefixes option
/// adds it.
func mountAdmin(_ routes: RoutesBuilder) {
  routes.get("admin", "stats", use: stats)
}

/// Tells how many stores the server made.
func stats(_ req: Request) throws -> Response {
  Response(body: "\(MemoryStore.made)")
}
