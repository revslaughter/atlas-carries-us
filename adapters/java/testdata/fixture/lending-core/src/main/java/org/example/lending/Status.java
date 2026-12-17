// The states of a book.
package org.example.lending;

/** Tells whether a book sits on the shelf or with a member. */
public enum Status implements Labelled {
    /** The book sits on the shelf. */
    ON_SHELF("on the shelf"),
    /** A member holds the book. */
    LENT("lent");

    /** The label for people. */
    private final String text;

    /** Builds a status with its label. */
    Status(String text) {
        this.text = text;
    }

    @Override
    public String label() {
        return text;
    }
}
