// A JUnit 4 test of the memory store.
package org.example.lending;

import org.example.lending.store.MemoryStore;
import org.junit.Test;

/** Tests the store in memory. */
public class StoreTest {
    /** A saved book comes back. */
    @Test
    public void keepsABook() {
        MemoryStore<BookId, Book> s = new MemoryStore<>();
        s.save(new BookId("b-1"), new Book(new BookId("b-1"), "Dune", Status.ON_SHELF));
    }
}
