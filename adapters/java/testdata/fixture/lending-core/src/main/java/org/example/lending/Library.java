// The library: the rules for lending books.
package org.example.lending;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.example.lending.annotations.Audited;
import org.example.lending.store.MemoryStore;
import org.example.lending.store.Store;

/**
 * Applies the lending rules to the books of a {@link Store}.
 *
 * <h2>Rules</h2>
 * <ol>
 *   <li>A member may borrow a book that sits on the shelf.</li>
 *   <li>A lent book goes back on the shelf on return.</li>
 * </ol>
 *
 * <p>For example:
 * <pre>{@code
 * Library lib = new Library();
 * lib.borrow(new BookId("b-1"));
 * }</pre>
 *
 * <blockquote>A library lends; it never sells.</blockquote>
 *
 * <p>See <a href="https://example.org/rules">the rules</a> and <b>never</b>
 * lend more than {@value #LIMIT} books, as <code>LIMIT</code> says.
 *
 * @author The lending team
 * @see Loan
 * @since 1.0
 */
public class Library {
    /** The most books that one member may hold. */
    public static final int LIMIT = 5;

    /** The library's name in messages. */
    protected static final String NAME = "lending";

    static {
        Ledger.version();
    }

    /** The books. */
    private final Store<BookId, Book> store;

    /** The record of loans; each constructor that runs the initializers opens it. */
    private final Ledger ledger = new Ledger();

    {
        ledger.open();
    }

    /**
     * Builds a library over a store.
     *
     * @param store the books
     */
    public Library(Store<BookId, Book> store) {
        this.store = store;
    }

    /** Builds a library over an empty store in memory. */
    public Library() {
        this(new MemoryStore<>());
    }

    /**
     * Finds a book by its ID.
     *
     * @param id the ID
     * @return the book, if the store holds it
     */
    public Optional<Book> find(BookId id) {
        return store.find(id);
    }

    /**
     * Finds the books whose title starts with a text.
     *
     * @param prefix the text
     * @param limit the most books to return
     * @return the books, sorted by title
     */
    public List<Book> find(String prefix, int limit) {
        return store.all().stream()
                .filter(b -> b.title().startsWith(prefix))
                .sorted()
                .limit(limit)
                .toList();
    }

    /**
     * Lends a book.
     *
     * @param id the book's ID
     * @return the open loan
     * @throws LendingException when the book does not exist or is lent
     * @see #giveBack(BookId)
     */
    @Audited(value = "borrow", level = 2)
    public Loan.Open borrow(BookId id) {
        Book book = find(id).orElseThrow(() -> new LendingException("no such book"));
        if (book.status() == Status.LENT) {
            throw new LendingException("the book is lent");
        }
        store.save(id, book.with(Status.LENT));
        Loan.Open loan = new Loan.Open(id, LocalDate.now());
        ledger.record(loan);
        return loan;
    }

    /**
     * Takes a book back.
     *
     * @param id the book's ID
     */
    public void giveBack(BookId id) {
        find(id).map(b -> b.with(Status.ON_SHELF)).ifPresent(b -> store.save(id, b));
        Runnable note = new Runnable() {
            @Override
            public void run() {
                ledger.open();
            }
        };
        note.run();
    }

    /**
     * Counts the books on the shelf.
     *
     * @deprecated Use {@link #find(String, int)} and count the result.
     */
    @Deprecated
    public int countOnShelf() {
        return (int) store.all().stream().map(Book::status).filter(Status.ON_SHELF::equals).count();
    }

    /** Lists the labels of every status. */
    @Deprecated(since = "1.1")
    static List<String> labels() {
        return List.of(Status.values()).stream().map(Labelled::label).toList();
    }
}
