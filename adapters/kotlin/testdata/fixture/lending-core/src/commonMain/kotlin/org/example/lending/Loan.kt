// The loans of the library: open ones, and closed ones with their end.

package org.example.lending

/** One loan of one book to one reader. */
sealed interface Loan {
  /** The lent book. */
  val book: Book

  /** A loan that runs. */
  data class Open(override val book: Book, val reader: String) : Loan

  /** A loan that ended. */
  data class Closed(override val book: Book, val days: Int) : Loan
}

/** The library's record of every loan. */
sealed class Ledger {
  /** The ledger that keeps loans in memory. */
  object InMemory : Ledger() {
    private val loans = mutableListOf<Loan>()

    /** Records one loan. */
    override fun record(loan: Loan) {
      loans += loan
    }
  }

  /** The ledger that forgets every loan. */
  data object Nowhere : Ledger() {
    /** Forgets the loan. */
    override fun record(loan: Loan) {}
  }

  /** Records one loan. */
  abstract fun record(loan: Loan)
}

/** Marks code that the library audits. */
@Target(AnnotationTarget.FUNCTION)
annotation class Audited(val reason: String)
