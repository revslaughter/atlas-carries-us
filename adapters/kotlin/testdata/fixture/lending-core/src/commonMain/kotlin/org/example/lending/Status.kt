// Where a book sits.

package org.example.lending

/** Something with a label for a reader. */
fun interface Labelled {
  /** Returns the label. */
  fun label(): String
}

/** Where a book is: on the shelf, lent, or lost. */
enum class Status(private val text: String) : Labelled {
  /** On the shelf, ready to lend. */
  ON_SHELF("on the shelf"),

  /** At a reader's home. */
  LENT("lent"),

  /** Gone for good. */
  LOST("lost") {
    override fun label(): String = "lost for good"
  };

  /** Returns the status's text. */
  override fun label(): String = text
}
