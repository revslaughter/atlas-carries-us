// The report for a terminal: a second project's part of the report package.
package org.example.lending.report;

import java.util.List;
import org.example.lending.Book;

/** Writes a report with a frame around it, for a terminal. */
public class ConsoleReport extends Report {
    /** Builds a report over some books. */
    public ConsoleReport(List<Book> books) {
        super(books);
    }

    @Override
    public String render() {
        return "[ " + super.render() + " ]";
    }
}
