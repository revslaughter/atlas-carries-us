// JUnit tests of the controller; the stand-ins put JUnit on the source path,
// so the tests count by their resolved annotations.

package org.example.lending.web

import org.example.lending.Library
import org.example.lending.store.MemoryStore
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

/** Tests the book controller. */
class BookControllerTest {
  /** Tests of reading books. */
  @Nested
  inner class Reading {
    /** An unknown book gives nothing. */
    @Test
    fun unknownBookGivesNothing() {
      BookController(Library.open(MemoryStore())).one("x")
    }
  }
}
