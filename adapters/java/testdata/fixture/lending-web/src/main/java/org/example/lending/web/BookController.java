// The books over HTTP, with Spring MVC.
package org.example.lending.web;

import java.util.List;
import org.example.lending.Book;
import org.example.lending.BookId;
import org.example.lending.Library;
import org.springframework.web.bind.annotation.*;

/** Serves the books of the library as JSON. */
@RestController
@RequestMapping(Routes.BOOKS)
public class BookController {
    /** The library. */
    private final Library library = new Library();

    /** Lists the books whose title starts with a text. */
    @GetMapping
    public List<Book> list(String prefix) {
        return library.find(prefix, Library.LIMIT);
    }

    /** Returns one book. */
    @GetMapping(Routes.ITEM)
    public Book one(@PathVariable("id") String id) {
        return library.find(new BookId(id)).orElseThrow();
    }

    /** Lends a book. */
    @PostMapping(path = Routes.ITEM + "/loan")
    public void borrow(@PathVariable("id") String id) {
        library.borrow(new BookId(id));
    }

    /** Takes a book back, with PUT or DELETE. */
    @RequestMapping(path = Routes.ITEM + "/loan", method = {RequestMethod.PUT, RequestMethod.DELETE})
    public void giveBack(@PathVariable("id") String id) {
        library.giveBack(new BookId(id));
    }

    /** Answers any method on the search path. */
    @RequestMapping("/search")
    public List<Book> search(String q) {
        return list(q);
    }
}
