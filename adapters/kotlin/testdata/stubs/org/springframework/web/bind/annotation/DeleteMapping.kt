// A stand-in for Spring's @DeleteMapping.

package org.springframework.web.bind.annotation

/** Maps a handler function to a path. */
annotation class DeleteMapping(vararg val value: String = [], val path: Array<String> = [])
