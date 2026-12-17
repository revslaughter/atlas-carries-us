// The loans over HTTP, with JAX-RS, which sits outside the class path.
package org.example.lending.web;

import jakarta.ws.rs.*;
import org.example.lending.BookId;
import org.example.lending.Library;
import org.example.lending.Loan;

/** Serves the loans of the library. */
@Path("/loans")
public class LoanResource {
    /** The library. */
    private final Library library = new Library();

    /** Opens a loan. */
    @POST
    @Path("{id}")
    public Loan.Open open(@PathParam("id") String id) {
        return library.borrow(new BookId(id));
    }

    /** Closes a loan. */
    @javax.ws.rs.DELETE
    @Path("{id}")
    public void close(@PathParam("id") String id) {
        library.giveBack(new BookId(id));
    }

    /** Hands the history to a sub-resource; it serves no request itself. */
    @Path("history")
    public LoanResource history() {
        return this;
    }
}
