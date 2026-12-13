// The ID of a book.
package org.example.lending;

/**
 * Names one book in the library.
 *
 * @param value the ID's text, such as {@code "b-1"}
 */
public record BookId(String value) {}
