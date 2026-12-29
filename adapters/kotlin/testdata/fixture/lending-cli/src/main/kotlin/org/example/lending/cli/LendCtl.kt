// The command line of the library.
@file:JvmName("LendCtl")

package org.example.lending.cli

import org.example.lending.BookId
import org.example.lending.Library
import org.example.lending.platformName
import org.example.lending.report.ConsoleReport
import org.example.lending.store.MemoryStore

/** Lends a book when the arguments say borrow, and prints a report. */
fun main(args: Array<String>) {
  val library = Library.open(MemoryStore())
  if (args.firstOrNull() == "borrow") library.borrow(BookId(args[1]), args[2])
  ConsoleReport().print(library)
  println(platformName())
}

/** The admin's tools. */
object Admin {
  /** Clears the store. */
  @JvmStatic
  fun main(args: Array<String>) {
    MemoryStore().all()
  }
}

/** A tool that starts from a companion object. */
class Stocktake {
  /** Starts the tool. */
  companion object {
    /** Counts the stock. */
    @JvmStatic
    fun main(args: Array<String>) {
      println(Library.open(MemoryStore()).stock)
    }
  }
}
