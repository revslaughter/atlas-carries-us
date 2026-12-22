// A stand-in for Ktor's HttpMethod.

package io.ktor.http

/** An HTTP method. */
class HttpMethod(val value: String) {
  /** The usual methods. */
  companion object {
    /** GET. */
    val Get = HttpMethod("GET")

    /** POST. */
    val Post = HttpMethod("POST")
  }
}
