// Integration checks of the web layer, in the folder that build.gradle marks as tests.
package org.example.lending.web;

import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/** Checks the book routes. */
class BookRoutesCheck {
    /** The checks of one book. */
    @Nested
    class OneBook {
        /** The controller lends a book. */
        @Test
        void lends() {
            new BookController().borrow("b-1");
        }
    }
}
