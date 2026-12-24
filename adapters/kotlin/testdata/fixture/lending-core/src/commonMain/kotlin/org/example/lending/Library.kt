// The library: the rules for lending a book and giving it back.

package org.example.lending

import org.example.lending.store.Store

/** The reason a loan fails, for a reader. */
class LendingException(message: String) : RuntimeException(message)

/**
 * Lends books to readers.
 *
 * ## Rules
 *
 * 1. A reader may borrow a book that sits on the shelf.
 * 2. A lent book comes back with [giveBack].
 *
 * > The library never lends a lost book.
 *
 * ```kotlin
 * val library = Library(MemoryStore())
 * library.borrow(BookId("b1"), "Ada")
 * ```
 *
 * @param T the kind of reader
 * @author The lending team
 * @since 1.0
 */
open class Library<T : Comparable<T>>(private val store: Store, val ledger: Ledger = Ledger.InMemory) {
  /** How many loans ran since the start. */
  var loans: Int = 0
    private set

  /** The reader who borrowed most. */
  lateinit var keen: String

  /** The books on the shelf, counted once on first use. */
  val stock: Int by lazy { store.all().size }

  /** The last book that someone asked for. */
  var lastAsked: String by Remember()

  init {
    store.open()
  }

  /** Makes a library over a store with the in-memory ledger. */
  constructor(store: Store, name: String) : this(store) {
    lastAsked = name
  }

  /**
   * Lends a book.
   *
   * @param id the book's shelf mark
   * @param reader who borrows it
   * @return the open loan
   * @throws LendingException when the book is lent or lost
   * @see Store.save
   */
  @Audited("loans")
  fun borrow(id: BookId, reader: T): Loan.Open {
    val book = find(id) ?: throw LendingException("no book $id")
    if (book.status != Status.ON_SHELF) throw LendingException("${book.shout()} is ${book.status.label()}")
    val lent = book.copy(status = Status.LENT)
    store.save(lent)
    loans += 1
    val loan = Loan.Open(lent, reader.toString())
    ledger.record(loan)
    return loan
  }

  /** Finds a book by its shelf mark. */
  fun find(id: BookId): Book? = store[id]

  /** Finds the books with a title. */
  fun find(title: String, limit: Int = 10): List<Book> = store.all().filter { it.title == title }.take(limit)

  /** Takes a book back. */
  open fun giveBack(vararg ids: BookId) {
    ids.mapNotNull(::find).forEach { store.save(it.copy(status = Status.ON_SHELF)) }
  }

  /** Joins two libraries' stock counts. */
  operator fun plus(other: Library<T>): Int = stock + other.stock

  /** Reports whether a book sits on the shelf. */
  infix fun has(id: BookId): Boolean = find(id)?.status == Status.ON_SHELF

  /** Counts down the days of a loan. */
  tailrec fun countDown(days: Int): Int = if (days <= 0) 0 else countDown(days - 1)

  /** Waits for a book to come back. */
  suspend fun await(id: BookId): Book? = find(id)

  /** Runs some code with each book. */
  inline fun each(action: (Book) -> Unit) = store.all().forEach(action)

  /** A library with its readers' names as strings. */
  companion object Factory {
    /** The ledger that a new library uses. */
    const val DEFAULT_LEDGER = "memory"

    /** Opens a library over a store. */
    fun open(store: Store): Library<String> = Library(store)
  }

  /** The library's view of one shelf. */
  inner class View(val shelf: Shelf) {
    /** Counts the lent books on the shelf. */
    fun lent(): Int = shelf.count { it.status == Status.LENT }
  }
}

/** Remembers the last value that someone set. */
class Remember {
  private var value = ""

  /** Returns the value. */
  operator fun getValue(thisRef: Any?, property: Any?): String = value

  /** Sets the value. */
  operator fun setValue(thisRef: Any?, property: Any?, v: String) {
    value = v
  }
}

/** Says which platform runs the library. */
expect fun platformName(): String

/** Tells the time on each platform. */
expect class Clock() {
  /** Returns the time in milliseconds. */
  fun now(): Long
}

/**
 * A library for tests and samples.
 */
@Deprecated("Use Library.open")
fun sampleLibrary(store: Store): Library<String> = Library.open(store)
