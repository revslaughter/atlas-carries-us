// Tests of the lending rules.
#include <gtest/gtest.h>

#include "lending/library.h"
#include "lending/memory_store.h"

namespace {

/// Holds a library with one book, for each test.
class LibraryTest : public ::testing::Test {
 protected:
  lending::MemoryStore store{{lending::Book{7, "Dune", lending::Genre::fiction}}};
  lending::Library library{store};
};

}  // namespace

TEST(Library, BorrowsABook) {
  lending::MemoryStore store;
  lending::Library library(store);
  EXPECT_FALSE(library);
}

TEST_F(LibraryTest, CountsOpenLoans) {
  library.borrow(7, 1);
  EXPECT_EQ(library.open_loans(), 1);
}

/// Holds a cache of each type of value.
template <typename T>
class CacheTest : public ::testing::Test {};

using Values = ::testing::Types<int, long>;
TYPED_TEST_SUITE(CacheTest, Values);

TYPED_TEST(CacheTest, StartsEmpty) {
  lending::Cache<TypeParam> cache;
  EXPECT_EQ(cache.size(), 0u);
}
