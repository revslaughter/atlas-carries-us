/// \file
/// The catalogue: how readers search books, sort them and walk over them.
#ifndef LENDING_CATALOGUE_H
#define LENDING_CATALOGUE_H

#include <concepts>
#include <functional>
#include <string>
#include <vector>

#include "lending/book.h"

/// \dir include/lending
/// The public headers of the lending library.

namespace lending {

/// \name Shapes
/// @{

/// Holds for a type that carries a catalogue number, as Book does.
template <typename T>
concept Numbered = requires(const T& t) {
  { t.id } -> std::convertible_to<BookId>;
};

/// @}

/// The number of shelves that a kind of item takes.
template <typename T>
constexpr int kShelvesFor = 1;

/// Names a type of item, as the catalogue prints it.
/// \tparam T the type of the item
template <typename T>
struct ItemName {
  /// Returns the name of the type.
  static const char* get() { return "item"; }
};

/// Names a book.
template <>
struct ItemName<Book> {
  static const char* get() { return "book"; }
};

/// Names a list after its items.
template <typename T>
struct ItemName<std::vector<T>> {
  static const char* get() { return ItemName<T>::get(); }
};

/// Decides whether a book belongs in a result.
using Filter = bool (*)(const Book&);

/// One entry of the catalogue.
struct Entry {
  /// Where the entry points: a shelf, or a note about a lost book.
  union {
    Shelf shelf;       ///< The shelf, for a book in the house.
    const char* note;  ///< The note, for a lost book.
  };
  bool lost = false;  ///< Says which member of the union holds.

  /// Compares two entries by their state.
  friend bool same_state(const Entry& a, const Entry& b) { return a.lost == b.lost; }
};

inline namespace v2 {

/// Sorts and searches books.
///
/// Read it with \ref Catalogue::search, or walk it with visit(). See also
/// `Entry` and the \link Library lending rules\endlink, and
/// <a href="https://example.org/catalogue">the manual</a>.
///
/// \note The catalogue copies each book.
/// \warning It does **not** lock.
class Catalogue : public std::vector<Book> {
 public:
  /// The most books that one search returns.
  static constexpr int kPage = 20;

  /// Adds a book.
  Catalogue& add(Book book);
  /// Returns the books that a filter lets through.
  ///
  /// \param filter the test that each book must pass
  /// \retval empty no book passed
  std::vector<Book> search(Filter filter) const;
  /// \copydoc search(Filter) const
  std::vector<Book> search(const std::function<bool(const Book&)>& filter, int limit = kPage) const;

  /// Compares two books by number, for sorting.
  bool operator()(const Book& a, const Book& b) const { return a.id < b.id; }

  /// Calls a visitor with each book.
  template <typename Visitor>
  void visit(Visitor&& visitor) const {
    for (const Book& book : *this) visitor(book);
  }

  /// Copies the catalogue into another kind of list.
  template <typename List>
  operator List*() const;

  /// Sorts the books by number.
  [[deprecated("Add the books in order.")]] void sort();
};

}  // namespace v2

/// Returns the number of an item.
template <Numbered T>
BookId number_of(const T& item) {
  return item.id;
}

/// Writes one item for a reader.
template <typename T>
std::string label(const T& item) {
  // Both calls wait for T: one function fits the first, and the second names
  // a member that Clang cannot look up.
  return std::to_string(number_of(item)) + item.shelf_mark();
}

/// Halves a number of books, and halves a number of loans.
int half(int books); long half(long loans);

/// Declares a pair of functions that open and close a branch.
#define LENDING_BRANCH(name) \
  void open_##name();        \
  void close_##name();

LENDING_BRANCH(harbour)

}  // namespace lending

#endif  // LENDING_CATALOGUE_H
