// A stand-in for Spring's @GetMapping.

package org.springframework.web.bind.annotation

/** Maps a handler function to a path. */
annotation class GetMapping(vararg val value: String = [], val path: Array<String> = [])
