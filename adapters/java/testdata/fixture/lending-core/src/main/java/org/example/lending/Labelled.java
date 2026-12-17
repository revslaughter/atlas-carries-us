// Things with a label for people.
package org.example.lending;

/** Gives a thing a label that a person reads. */
public interface Labelled {
    /** The label of a thing without one. */
    String UNKNOWN = "?";

    /**
     * Returns the label.
     *
     * @return the label, never empty
     */
    String label();

    /** {@return the label in capitals} */
    default String shout() {
        return label().toUpperCase();
    }
}
