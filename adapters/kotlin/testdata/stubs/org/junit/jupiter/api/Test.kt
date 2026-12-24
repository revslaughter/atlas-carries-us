// A stand-in for JUnit's @Test and @Nested, so that the fixture's JUnit
// tests count by their resolved types.

package org.junit.jupiter.api

/** Marks a test function. */
annotation class Test

/** Marks an inner class that holds more tests. */
annotation class Nested
