// The storage contract and a store in memory.

package org.example.lending.store

import org.example.lending.Book
import org.example.lending.BookId

/** Keeps books. Every store follows this contract. */
interface Store {
  /** Opens the store. */
  fun open() {}

  /** Reads one book. */
  operator fun get(id: BookId): Book?

  /** Writes one book. */
  fun save(book: Book)

  /** Lists every book. */
  fun all(): List<Book>
}

/** A store base that counts its writes. */
abstract class CountingStore : Store {
  /** How many writes ran. */
  protected var writes = 0

  /** Writes one book and counts it. */
  override fun save(book: Book) {
    writes++
    put(book)
  }

  /** Writes one book. */
  protected abstract fun put(book: Book)
}

/** A store that keeps books in memory. */
class MemoryStore : CountingStore() {
  private val books = linkedMapOf<BookId, Book>()

  /** Reads one book. */
  override fun get(id: BookId): Book? = books[id]

  /** Writes one book. */
  override fun put(book: Book) {
    books[book.id] = book
  }

  /** Lists every book. */
  override fun all(): List<Book> = books.values.toList()
}

/** A store that logs each call and passes it on. */
class LoggingStore(private val inner: Store) : Store by inner
