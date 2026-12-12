// The lendd server: it builds the library and serves it over HTTP.

import LendingCore
import Vapor

/// Starts the server.
@main
struct LendDaemon {
  /// Builds the application, registers the routes and serves.
  static func main() throws {
    let app = Application()
    let library = Library(store: MemoryStore([Book(id: "b1", title: "Dune")]))
    try routes(app, library: library)
    try app.run()
  }
}
