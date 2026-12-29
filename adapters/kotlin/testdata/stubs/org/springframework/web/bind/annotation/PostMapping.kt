// A stand-in for Spring's @PostMapping.

package org.springframework.web.bind.annotation

/** Maps a handler function to a path. */
annotation class PostMapping(vararg val value: String = [], val path: Array<String> = [])
