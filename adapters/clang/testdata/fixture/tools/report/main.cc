/// \mainpage The lending library
///
/// An invented library that lends books. Start at lending::Library.

// report: prints every book of a small catalogue.
#include <cstdio>

#include "lending/catalogue.h"

/// Prints one book.
static void print(const lending::Book& book) { std::puts(lending::describe(book).c_str()); }

/// Prints the catalogue.
int main() {
  lending::Catalogue catalogue;
  catalogue.add({1, "Emma", lending::Genre::fiction}).add({2, "Cosmos", lending::Genre::science});
  catalogue.visit(print);
  return lending::number_of(catalogue.front()) == 1 ? 0 : 1;
}
