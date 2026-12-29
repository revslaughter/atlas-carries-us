// A stand-in for Spring's @RestController and @PathVariable.

package org.springframework.web.bind.annotation

/** Marks a class whose functions answer HTTP requests. */
annotation class RestController

/** Binds a parameter to a part of the path. */
annotation class PathVariable(val value: String = "")
