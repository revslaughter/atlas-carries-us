/// \file
/// The lending rules: who may borrow which book, and for how long.
#pragma once

#include <memory>
#include <ostream>
#include <string>
#include <vector>

#include "lending/book.h"
#include "lending/store.h"

namespace lending {

/// Applies the lending rules to the books of one store.
///
/// A library never owns its books; it reaches them through a Store.
///
/// ```
/// lending::MemoryStore store;
/// lending::Library library(store);
/// library.borrow(7, 1);
/// ```
class Library {
 public:
  /// Tells a caller why a loan failed.
  struct Refusal {
    BookId book;         ///< The book that stays on the shelf.
    std::string reason;  ///< Why, in words.
  };

  /// Makes a library on top of a store.
  ///
  /// \param store the store that holds the books; it must outlive the library
  explicit Library(Store& store);

  /// Closes the library.
  ~Library();

  /// Lends a book to a member.
  ///
  /// - The book must sit on the shelf.
  /// - The member must hold fewer than kMaxLoans books.
  ///
  /// \param[in] id the book's catalogue number
  /// \param[in] member the member's card number
  /// \return the loan
  /// \throws Library::Refusal when the rules forbid the loan
  /// \since 1.0
  Loan borrow(BookId id, MemberId member);

  /// Takes a book back.
  /// \param loan the loan that ends
  void give_back(const Loan& loan);

  /// Finds a book by number.
  std::optional<Book> find(BookId id) const;

  /// Finds a book by its title.
  std::optional<Book> find(const std::string& title) const;

  /// Says whether the library has open loans.
  explicit operator bool() const;

  /// Makes a library with an empty store in memory.
  static std::unique_ptr<Library> in_memory();

  /// Says how many loans stand open.
  int open_loans() const { return static_cast<int>(loans_.size()); }

 private:
  Store& store_;              ///< Where the books live.
  std::vector<Loan> loans_;   ///< The open loans.
  BookCache cache_;           ///< Recent lookups.
};

/// Writes a short report of a library to a stream.
std::ostream& operator<<(std::ostream& out, const Library& library);

/// Counts the open loans of every library in a list.
int total_loans(const std::vector<const Library*>& libraries);

}  // namespace lending
