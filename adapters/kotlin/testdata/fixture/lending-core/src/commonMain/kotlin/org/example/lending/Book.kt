// The books of the library and how a reader names them.

package org.example.lending

import kotlinx.serialization.Serializable

/**
 * A book of the library.
 *
 * Each book has one [id] and one [title]. See [Library.borrow] for how a
 * reader takes one home.
 *
 * @property id the shelf mark
 * @property title the title, as printed on the cover
 * @constructor Makes a book that nobody has borrowed.
 * @param status where the book is now
 */
@Serializable
data class Book(val id: BookId, val title: String, var status: Status = Status.ON_SHELF) : Labelled {
  /** Returns the book's title and its status. */
  override fun label(): String = "$title (${status.label()})"
}

/** A shelf mark, kept apart from other strings by its own type. */
@JvmInline
value class BookId(val value: String)

/**
 * Names a book for a reader.
 *
 * @receiver the book to name
 * @return the title in capitals
 * @sample org.example.lending.samples.shout
 */
fun Book.shout(): String = title.uppercase()

/** The number of words in a book's title. */
val Book.words: Int
  get() = title.split(' ').size

/** A list of books, as the store keeps them. */
typealias Shelf = List<Book>
