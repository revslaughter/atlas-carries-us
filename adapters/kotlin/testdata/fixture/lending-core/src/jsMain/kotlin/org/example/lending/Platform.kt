// The browser's side of the platform declarations, which the adapter leaves
// out.

package org.example.lending

/** Says that a browser runs the library. */
actual fun platformName(): String = "browser"
