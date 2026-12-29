// A stand-in for Ktor's Application, so that the fixture's routes resolve.
// The adapter reads it from the sourcepath and keeps it off the map.

package io.ktor.server.application

/** A running server application. */
class Application

/** The call that a route handles. */
class ApplicationCall {
  /** Answers the call with a text. */
  suspend fun respondText(text: String) {}
}
