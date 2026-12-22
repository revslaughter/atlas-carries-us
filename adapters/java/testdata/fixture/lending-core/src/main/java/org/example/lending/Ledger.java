// The record of every loan.
package org.example.lending;

import java.util.ArrayList;
import java.util.List;

/** Writes down each loan, in order. */
final class Ledger {
    /** The loans, oldest first. */
    private final List<Loan> loans = new ArrayList<>();

    /** Returns the ledger's format version. */
    static int version() {
        return 2;
    }

    /** Opens the ledger for writing. */
    void open() {
        loans.clear();
    }

    /** Writes one loan down. */
    void record(Loan loan) {
        loans.add(loan);
    }
}
