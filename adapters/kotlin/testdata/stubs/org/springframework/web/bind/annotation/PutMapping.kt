// A stand-in for Spring's @PutMapping.

package org.springframework.web.bind.annotation

/** Maps a handler function to a path. */
annotation class PutMapping(vararg val value: String = [], val path: Array<String> = [])
