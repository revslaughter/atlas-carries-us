// A stand-in for Ktor's routing DSL: routing, route, method, handle and the
// verbs, with the same names and receivers as Ktor's own.

package io.ktor.server.routing

import io.ktor.http.HttpMethod
import io.ktor.server.application.Application
import io.ktor.server.application.ApplicationCall

/** A node of the routing tree. */
open class Route {
  /** The call of the route's handler. */
  val call: ApplicationCall = ApplicationCall()
}

/** The routing tree's root. */
class Routing : Route()

/** Starts the routing tree of an application. */
fun Application.routing(configure: Routing.() -> Unit): Routing = Routing().apply(configure)

/** Adds a path segment. */
fun Route.route(path: String, build: Route.() -> Unit): Route = this

/** Adds a path segment for one method. */
fun Route.route(path: String, method: HttpMethod, build: Route.() -> Unit): Route = this

/** Selects one method. */
fun Route.method(method: HttpMethod, body: Route.() -> Unit): Route = this

/** Handles the calls that reach this route. */
fun Route.handle(body: suspend Route.() -> Unit) {}

/** Handles GET. */
fun Route.get(path: String, body: suspend Route.() -> Unit): Route = this

/** Handles GET on this route's own path. */
fun Route.get(body: suspend Route.() -> Unit): Route = this

/** Handles POST. */
fun Route.post(path: String, body: suspend Route.() -> Unit): Route = this

/** Handles DELETE. */
fun Route.delete(path: String, body: suspend Route.() -> Unit): Route = this
