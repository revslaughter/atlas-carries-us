// The library's HTTP server with Ktor: one routing block and the routes of
// the books in their own function.

package org.example.lending.web

import io.ktor.http.HttpMethod
import io.ktor.server.application.Application
import io.ktor.server.routing.Route
import io.ktor.server.routing.delete
import io.ktor.server.routing.get
import io.ktor.server.routing.handle
import io.ktor.server.routing.method
import io.ktor.server.routing.post
import io.ktor.server.routing.route
import io.ktor.server.routing.routing
import org.example.lending.BookId
import org.example.lending.Library
import org.example.lending.store.MemoryStore

/** The path of the health check. */
const val HEALTH = "/health"

/** Sets up the routes of the server. */
fun Application.module() {
  val library = Library.open(MemoryStore())
  routing {
    get(HEALTH) { call.respondText("ok") }
    route("/api") {
      bookRoutes(library)
      route("/loans", HttpMethod.Post) {
        handle { call.respondText("lent") }
      }
    }
    method(HttpMethod.Get) {
      route("/about") {
        handle { call.respondText("about") }
      }
    }
  }
}

/** Serves the books of a library under the current path. */
fun Route.bookRoutes(library: Library<String>) {
  route("/books") {
    get { call.respondText(library.stock.toString()) }
    get("/{id}") { call.respondText(library.find(BookId("b1"))?.title ?: "none") }
    post("/{id}/loan") { library.borrow(BookId("b1"), "web") }
  }
}

/** Serves the admin routes; no routing block calls it, so its routes start at the root. */
fun Route.adminRoutes() {
  delete("/cache") { call.respondText("cleared") }
}
