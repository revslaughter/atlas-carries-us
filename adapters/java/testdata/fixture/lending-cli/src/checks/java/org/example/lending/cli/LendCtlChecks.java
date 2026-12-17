// TestNG checks of the command line, in the test folder that the pom.xml names.
package org.example.lending.cli;

import org.testng.annotations.Test;

/** Checks the commands; TestNG runs each public method. */
@Test
public class LendCtlChecks {
    /** The borrow command lends a book. */
    public void borrows() {
        LendCtl.main(new String[] {"borrow", "b-1"});
    }

    /** A private helper is no test. */
    private void helper() {}
}
