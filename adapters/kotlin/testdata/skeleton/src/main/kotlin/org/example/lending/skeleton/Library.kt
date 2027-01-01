// The skeleton fixture of the invented lending library: one class, which
// the adapter does not read yet.

package org.example.lending.skeleton

/** Lends books to readers. */
class Library {
  /** Lends one book and reports whether the loan succeeded. */
  fun lend(title: String): Boolean = title.isNotEmpty()
}
