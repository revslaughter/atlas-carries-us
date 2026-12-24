// A stand-in for Spring's @RequestMapping and RequestMethod.

package org.springframework.web.bind.annotation

/** The HTTP methods of a mapping. */
enum class RequestMethod { GET, POST, PUT, DELETE, PATCH }

/** Maps a controller or a handler function to a path and methods. */
annotation class RequestMapping(
  vararg val value: String = [],
  val path: Array<String> = [],
  val method: Array<RequestMethod> = [],
)
