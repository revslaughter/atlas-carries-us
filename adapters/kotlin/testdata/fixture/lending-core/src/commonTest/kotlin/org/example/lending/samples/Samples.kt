// Samples that the docs show.

package org.example.lending.samples

import org.example.lending.Book
import org.example.lending.BookId
import org.example.lending.shout

/** Shouts a book's title. */
fun shout() {
  val book = Book(BookId("b1"), "Dune")
  println(book.shout())
}
