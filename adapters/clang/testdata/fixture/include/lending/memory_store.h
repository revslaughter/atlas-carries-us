/// \file
/// A store that keeps its books in memory, for tests and small libraries.
#pragma once

#include <map>

#include "lending/store.h"

namespace lending {

/// Keeps books in a map, in memory.
class MemoryStore final : public Store {
 public:
  /// Makes an empty store.
  MemoryStore() = default;

  /// Makes a store that holds the given books.
  explicit MemoryStore(const std::vector<Book>& books);

  MemoryStore(const MemoryStore&) = delete;

  std::optional<Book> find(BookId id) const override;
  void save(const Book& book) override;
  std::vector<Book> all() const override;

  /// Says how many stores the program made.
  static int count();

 private:
  std::map<BookId, Book> books_;  ///< The books, by number.
  static int made_;               ///< How many stores the program made.
};

}  // namespace lending
