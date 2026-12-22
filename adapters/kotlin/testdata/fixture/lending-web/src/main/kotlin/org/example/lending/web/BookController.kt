// The library's HTTP API with Spring MVC.

package org.example.lending.web

import org.example.lending.Book
import org.example.lending.BookId
import org.example.lending.Library
import org.springframework.web.bind.annotation.GetMapping
import org.springframework.web.bind.annotation.PathVariable
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RequestMethod
import org.springframework.web.bind.annotation.RestController

/** The paths of the API. */
object Paths {
  /** The root of the books. */
  const val BOOKS = "/books"

  /** One book's loan. */
  const val LOAN = "/{id}/loan"
}

/** Answers requests about books. */
@RestController
@RequestMapping(Paths.BOOKS)
class BookController(private val library: Library<String>) {
  /** Returns one book. */
  @GetMapping("/{id}")
  fun one(@PathVariable id: String): Book? = library.find(BookId(id))

  /** Lends one book. */
  @PostMapping(Paths.LOAN)
  fun lend(@PathVariable id: String) = library.borrow(BookId(id), "api")

  /** Takes one book back, by PUT or DELETE. */
  @RequestMapping(value = ["/{id}/return", "/{id}/back"], method = [RequestMethod.PUT, RequestMethod.DELETE])
  fun giveBack(@PathVariable id: String) = library.giveBack(BookId(id))
}
