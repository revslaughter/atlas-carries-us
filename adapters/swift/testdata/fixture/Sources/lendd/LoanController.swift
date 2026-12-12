// The routes for loans, grouped in one controller.

import LendingCore
import Vapor

/// Serves the loans of one library.
struct LoanController: RouteCollection {
  /// The library to lend from.
  let library: Library

  /// Registers the loan routes under `loans`.
  func boot(routes: RoutesBuilder) throws {
    let loans = routes.grouped("loans")
    loans.post(use: create)
    loans.delete(":id", use: remove)
  }

  /// Lends a book.
  func create(_ req: Request) throws -> Response {
    let loan = try library.borrow(req.parameters["book"] ?? "", for: Member(name: "web"))
    return Response(body: loan.book)
  }

  /// Takes a book back.
  func remove(_ req: Request) throws -> Response {
    try library.giveBack(req.parameters["id"] ?? "")
    return Response(body: "back")
  }
}
