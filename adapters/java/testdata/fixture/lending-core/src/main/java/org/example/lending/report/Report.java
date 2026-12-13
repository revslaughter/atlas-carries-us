// A report on the library's stock.
package org.example.lending.report;

import java.util.List;
import lombok.Getter;
import org.example.lending.Book;

/** Sums up the books of the library. */
public class Report {
    /** The books that the report covers. */
    @Getter
    private final List<Book> books;

    /** Builds a report over some books. */
    public Report(List<Book> books) {
        this.books = books;
    }

    /** Writes the report as text. */
    public String render() {
        return books.size() + " books";
    }
}
