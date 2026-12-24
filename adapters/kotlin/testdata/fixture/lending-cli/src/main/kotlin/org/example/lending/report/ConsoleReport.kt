// The report for a terminal: the command line's part of the report package.

package org.example.lending.report

import org.example.lending.Library

/** Prints a report to the terminal. */
class ConsoleReport : Report {
  /** Prints the stock and the loans. */
  override fun print(library: Library<String>) {
    println(ReportFormat.line("stock", library.stock))
  }
}
