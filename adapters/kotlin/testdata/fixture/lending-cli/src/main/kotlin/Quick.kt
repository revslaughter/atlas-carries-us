// A file in the default package: a quick count of a new library's stock.

/** Prints how many books a new library holds. */
fun main() {
  println(org.example.lending.Library.open(org.example.lending.store.MemoryStore()).stock)
}
