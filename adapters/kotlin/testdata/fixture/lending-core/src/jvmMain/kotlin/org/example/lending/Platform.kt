// The JVM's side of the platform declarations.

package org.example.lending

/** Says that the JVM runs the library. */
actual fun platformName(): String = "JVM " + System.getProperty("java.version")

/** Tells the time with the JVM's clock. */
actual class Clock actual constructor() {
  /** Returns the time in milliseconds. */
  actual fun now(): Long = System.currentTimeMillis()
}
