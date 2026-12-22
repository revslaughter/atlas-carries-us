// A stand-in for Vapor's routing API, with Vapor's names and shapes. It does
// nothing at run time; the fixture only needs it to compile.

/// Names an HTTP method.
public enum HTTPMethod: String, Sendable {
  case GET, POST, PUT, PATCH, DELETE
}

/// Holds one incoming request.
public final class Request {
  /// The path parameters of the matched route.
  public var parameters: [String: String] = [:]

  /// Makes an empty request.
  public init() {}
}

/// Holds one outgoing response.
public struct Response {
  /// The body text.
  public var body: String

  /// Makes a response with a body.
  public init(body: String) { self.body = body }
}

/// Registers routes, as Vapor's protocol of the same name does.
public protocol RoutesBuilder: AnyObject {
  /// Adds one route to the builder.
  func add(_ method: HTTPMethod, _ path: [String], _ handler: @escaping (Request) throws -> Response)
}

/// Groups routes under a common job, as Vapor's protocol does.
public protocol RouteCollection {
  /// Registers the collection's routes.
  func boot(routes: RoutesBuilder) throws
}

/// Adds a path prefix to every route of an outer builder.
public final class GroupedRoutes: RoutesBuilder {
  /// The builder that receives the routes.
  let outer: RoutesBuilder
  /// The path segments before each route's own path.
  let prefix: [String]

  /// Makes a builder that adds `prefix` before each route of `outer`.
  init(outer: RoutesBuilder, prefix: [String]) {
    self.outer = outer
    self.prefix = prefix
  }

  /// Adds the route to the outer builder, under the prefix.
  public func add(_ method: HTTPMethod, _ path: [String], _ handler: @escaping (Request) throws -> Response) {
    outer.add(method, prefix + path, handler)
  }
}

extension RoutesBuilder {
  /// Registers a GET route.
  @discardableResult
  public func get(_ path: String..., use handler: @escaping (Request) throws -> Response) -> Self {
    add(.GET, path, handler)
    return self
  }

  /// Registers a POST route.
  @discardableResult
  public func post(_ path: String..., use handler: @escaping (Request) throws -> Response) -> Self {
    add(.POST, path, handler)
    return self
  }

  /// Registers a DELETE route.
  @discardableResult
  public func delete(_ path: String..., use handler: @escaping (Request) throws -> Response) -> Self {
    add(.DELETE, path, handler)
    return self
  }

  /// Registers a route for any method.
  @discardableResult
  public func on(_ method: HTTPMethod, _ path: String..., use handler: @escaping (Request) throws -> Response) -> Self {
    add(method, path, handler)
    return self
  }

  /// Returns a builder that adds a path prefix.
  public func grouped(_ path: String...) -> RoutesBuilder {
    GroupedRoutes(outer: self, prefix: path)
  }

  /// Runs a closure with a builder that adds a path prefix.
  public func group(_ path: String..., configure: (RoutesBuilder) throws -> Void) rethrows {
    try configure(GroupedRoutes(outer: self, prefix: path))
  }

  /// Lets a collection register its routes.
  public func register(collection: RouteCollection) throws {
    try collection.boot(routes: self)
  }
}

/// Runs a web application, as Vapor's class does.
public final class Application: RoutesBuilder {
  /// The routes, as method and path.
  public private(set) var routes: [String] = []

  /// Makes an application.
  public init() {}

  /// Records a route.
  public func add(_ method: HTTPMethod, _ path: [String], _ handler: @escaping (Request) throws -> Response) {
    routes.append(method.rawValue + " /" + path.joined(separator: "/"))
  }

  /// Serves requests until the process stops.
  public func run() throws {}
}
