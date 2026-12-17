// JUnit 5 tests of the library; JUnit sits outside the class path.
package org.example.lending;

import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;

/** Tests the lending rules. */
class LibraryTest {
    /** A library finds nothing in an empty store. */
    @Test
    void findsNothingInAnEmptyStore() {
        Library lib = new Library();
        Assertions.assertTrue(lib.find(new BookId("b-1")).isEmpty());
    }

    /** Counting works more than once. */
    @RepeatedTest(2)
    void countsTheShelf() {
        new Library().countOnShelf();
    }

    /** The tests of a loan. */
    @Nested
    class Borrowing {
        /** A lent book cannot go out again. */
        @Test
        void refusesALentBook() {
            Library lib = new Library();
            Assertions.assertThrows(LendingException.class, () -> lib.borrow(new BookId("b-1")));
        }

        /** A status has a label. */
        @ParameterizedTest
        void labelsEachStatus(Status s) {
            Assertions.assertFalse(s.label().isEmpty());
        }

        /** A helper, not a test. */
        void helper() {
            new Library().giveBack(new BookId("b-2"));
        }
    }
}
