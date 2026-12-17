// The command line of the library.
package org.example.lending.cli;

import org.example.lending.BookId;
import org.example.lending.Library;
import org.example.lending.report.ConsoleReport;

/** Lends books from a shell: {@code lendctl borrow <id>}. */
public final class LendCtl {
    /** Holds the entry point only. */
    private LendCtl() {}

    /**
     * Runs one command.
     *
     * @param args the command and its arguments
     */
    public static void main(String[] args) {
        Library lib = new Library();
        if (args.length == 2 && args[0].equals("borrow")) {
            lib.borrow(new BookId(args[1]));
        }
        System.out.println(new ConsoleReport(lib.find("", Library.LIMIT)).render());
    }

    /** The administrator's tool, which the JDK 25 launcher runs through an instance main. */
    static class Admin {
        /** Prints the stock. */
        void main() {
            System.out.println(new ConsoleReport(new Library().find("", 10)).render());
        }
    }
}
