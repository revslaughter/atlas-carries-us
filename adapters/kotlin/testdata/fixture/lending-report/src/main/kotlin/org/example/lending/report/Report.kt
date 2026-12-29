// The report contract, shared by the report package's two projects.

package org.example.lending.report

import org.example.lending.Library

/** Writes a report about a library. */
interface Report {
  /** Writes the report. */
  fun print(library: Library<String>)
}

/** A report that writes nothing. */
internal class SilentReport : Report {
  /** Writes nothing. */
  override fun print(library: Library<String>) {
    ReportFormat.line("silent", 0)
  }
}
