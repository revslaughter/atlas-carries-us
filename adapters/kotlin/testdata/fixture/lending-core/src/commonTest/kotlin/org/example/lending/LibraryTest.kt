// Tests of the library with kotlin.test; the library sits outside the class
// path, so the tests count by the file's imports.

package org.example.lending

import kotlin.test.Test
import kotlin.test.assertEquals
import org.example.lending.store.MemoryStore

/** Tests lending. */
class LibraryTest {
  /** A free book goes to its reader. */
  @Test
  fun lendsAFreeBook() {
    val store = MemoryStore()
    store.save(Book(BookId("b1"), "Dune"))
    val loan = Library<String>(store).borrow(BookId("b1"), "Ada")
    assertEquals(Status.LENT, loan.book.status)
  }

  /** Not a test: a helper. */
  fun helper() = Ledger.Nowhere
}
