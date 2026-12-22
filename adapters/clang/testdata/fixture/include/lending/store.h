/// \file
/// The storage contract: an abstract store, and a small cache in front of it.
#pragma once

#include <map>
#include <optional>
#include <vector>

#include "lending/book.h"

namespace lending {

/**
 * Keeps books somewhere: in memory, in a file or in a database.
 *
 * Each implementation overrides every member function.
 */
class Store {
 public:
  virtual ~Store() = default;

  /**
   * Finds a book by its catalogue number.
   *
   * @param id the catalogue number
   * @return the book, or nothing when the store holds no such book
   */
  virtual std::optional<Book> find(BookId id) const = 0;

  //! Saves a book, and replaces any book with the same number.
  virtual void save(const Book& book) = 0;

  //! Lists every book, in no fixed order.
  virtual std::vector<Book> all() const = 0;
};

/// Remembers the last values that a lookup returned.
///
/// \tparam T the type of the values
template <typename T>
class Cache {
 public:
  /// Remembers a value under a key.
  void put(int key, T value) { items_[key] = value; }

  /// Returns the value under a key, if the cache holds one.
  std::optional<T> get(int key) const;

  /// Says how many values the cache holds.
  std::size_t size() const { return items_.size(); }

 private:
  std::map<int, T> items_;  ///< The values, by key.
};

template <typename T>
std::optional<T> Cache<T>::get(int key) const {
  auto it = items_.find(key);
  if (it == items_.end()) return std::nullopt;
  return it->second;
}

/// Returns the value under a key, or a fallback.
///
/// \tparam T the type of the values
/// \param cache the cache to read
/// \param key the key to look up
/// \param fallback the value to return when the key is missing
template <typename T>
T find_or(const Cache<T>& cache, int key, T fallback) {
  auto found = cache.get(key);
  return found ? *found : fallback;
}

/// A cache of books, as most callers need one.
template <typename T>
using CacheOf = Cache<T>;

/// The cache that a library keeps in front of its store.
using BookCache = CacheOf<Book>;

}  // namespace lending
