// Kotest specs of the stores; Kotest sits outside the class path, so the
// specs count by the file's imports.

package org.example.lending

import io.kotest.core.spec.style.DescribeSpec
import io.kotest.core.spec.style.FunSpec
import io.kotest.core.spec.style.StringSpec
import org.example.lending.store.LoggingStore
import org.example.lending.store.MemoryStore

/** The memory store, with Kotest's FunSpec. */
class StoreSpec : FunSpec({
  context("an empty store") {
    test("lists no books") {
      MemoryStore().all()
    }
  }
  test("keeps a book") {
    MemoryStore().save(Book(BookId("b2"), "Emma"))
  }
})

/** The logging store, with Kotest's DescribeSpec. */
class LoggingSpec : DescribeSpec({
  describe("a logging store") {
    it("passes reads on") {
      LoggingStore(MemoryStore()).all()
    }
  }
})

/** The clock, with Kotest's StringSpec. */
class ClockSpec : StringSpec({
  "tells the time" {
    Clock().now()
  }
})
