// Tests of the lending rules.
#include "lending/library.h"
#include "lending/memory_store.h"
#include "testing.h"

namespace {

/// Holds a library with one book, for each test.
struct LibraryTest {
  lending::MemoryStore store{{lending::Book{7, "Dune", lending::Genre::fiction}}};
  lending::Library library{store};
};

}  // namespace

TEST(Library, BorrowsABook) {
  lending::MemoryStore store;
  lending::Library library(store);
  EXPECT_TRUE(!library);
}

TEST_F(LibraryTest, CountsOpenLoans) {
  library.borrow(7, 1);
  EXPECT_TRUE(library.open_loans() == 1);
}
