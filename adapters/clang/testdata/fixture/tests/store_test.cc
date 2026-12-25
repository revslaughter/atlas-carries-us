// Tests of the stores, in the Catch2 style.
#include <catch2/catch_test_macros.hpp>

#include "lending/memory_store.h"

TEST_CASE("a memory store finds what it saves", "[store]") {
  lending::MemoryStore store;
  store.save(lending::Book{3, "Emma", lending::Genre::fiction});
  REQUIRE(store.find(3).has_value());
}

TEST_CASE("a cache returns its fallback") {
  lending::Cache<int> cache;
  REQUIRE(lending::find_or(cache, 1, 9) == 9);
}
