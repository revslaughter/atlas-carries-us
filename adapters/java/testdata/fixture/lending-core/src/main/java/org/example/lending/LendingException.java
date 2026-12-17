// The error of a refused loan.
package org.example.lending;

/** Tells that the library refused a loan, and why. */
public class LendingException extends RuntimeException {
    /** Keeps the serial form stable. */
    private static final long serialVersionUID = 1L;

    /** Builds the error with its reason. */
    public LendingException(String reason) {
        super(reason);
    }
}
