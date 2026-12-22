// A Java helper that the Kotlin reports call; the Kotlin adapter reads it to
// resolve the calls, and keeps it off the map.

package org.example.lending.report;

/** Formats the lines of a report. */
public final class ReportFormat {
    private ReportFormat() {}

    /** Formats one line. */
    public static String line(String name, int value) {
        return name + ": " + value;
    }
}
