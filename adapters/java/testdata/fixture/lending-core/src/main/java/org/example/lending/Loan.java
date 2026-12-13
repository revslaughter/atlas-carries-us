// The loans of the library.
package org.example.lending;

import java.time.LocalDate;

/** Records that a member took a book, open or closed. */
public sealed interface Loan permits Loan.Open, Loan.Closed {
    /** Returns the book of the loan. */
    BookId book();

    /**
     * A loan whose book the member still holds.
     *
     * @param book the book
     * @param since the day the member took it
     */
    record Open(BookId book, LocalDate since) implements Loan {
        /** Closes the loan on a day. */
        public Closed close(LocalDate on) {
            return new Closed(book, since, on);
        }
    }

    /**
     * A loan whose book came back.
     *
     * @param book the book
     * @param since the day the member took it
     * @param until the day it came back
     */
    record Closed(BookId book, LocalDate since, LocalDate until) implements Loan {}
}
