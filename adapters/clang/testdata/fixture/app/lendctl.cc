// lendctl: lends one book from the command line and prints the library.
#include <cstdlib>
#include <iostream>

#include "lending/library.h"
#include "lending/memory_store.h"

namespace {

/// Reads a number from an argument, or 0.
int parse_number(const char* text) { return std::atoi(text); }

}  // namespace

/// Lends the book that the first argument names to member 1.
int main(int argc, char** argv) {
  lending::MemoryStore store({lending::Book{7, "Dune", lending::Genre::fiction}});
  lending::Library library(store);
  int id = argc > 1 ? parse_number(argv[1]) : 7;
  lending::Loan loan = library.borrow(id, 1);
  std::cout << library << "\n" << lending::describe(lending::Book{loan.book, "", lending::Genre::fiction}) << "\n";
  return 0;
}
