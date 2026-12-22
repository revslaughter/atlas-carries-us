/// \file
/// The shared vocabulary of the lending library: books, genres and loans.
///
/// Every other file speaks these words.
#ifndef LENDING_BOOK_H
#define LENDING_BOOK_H

#include <string>

/// The version of the library, as text.
#define LENDING_VERSION "1.0"

/// Stops the program when `cond` does not hold.
/// \param cond the condition to check
#define LENDING_CHECK(cond) ((cond) ? (void)0 : ::lending::fail(#cond))

namespace lending {

/// A book's catalogue number.
using BookId = int;

/// A member's card number, the C way.
typedef long MemberId;

/// How many books one member may hold at once.
constexpr int kMaxLoans = 3;

/// Counts the loans that the library made since it started.
extern int loans_made;

/// Says what kind of book a copy holds.
enum class Genre {
  fiction,  ///< Stories.
  science,  ///< Facts about the world.
  history,  ///< Facts about the past.
};

/// Says where a copy sits, as plain numbers for older code.
enum Shelf { kFront = 1, kBack = 2 };

/// One copy of a book.
///
/// A copy carries its catalogue number and its title, as printed.
/// \see Library
struct Book {
  BookId id = 0;        ///< The catalogue number.
  std::string title;    ///< The title, as printed.
  Genre genre = Genre::fiction;

  /// Reports whether two copies carry the same number.
  bool operator==(const Book& other) const noexcept;
};

/// Holds either a number or a short code, in the same bytes.
union Tag {
  int number;  ///< A numeric tag.
  char code[4];  ///< A short code.
};

/// Records that a member holds a book.
struct Loan {
  BookId book;      ///< The book on loan.
  MemberId member;  ///< The member who holds it.
};

/// Stops the program with a message.
///
/// @param what the condition that failed
/// @throws std::logic_error always, when the build allows exceptions
[[noreturn]] void fail(const char* what);

/// Formats a book for a person to read.
std::string describe(const Book& book);

/// Formats a book with a prefix.
///
/// \deprecated Use describe(const Book&) and add the prefix yourself.
std::string describe(const Book& book, const std::string& prefix);

}  // namespace lending

#endif  // LENDING_BOOK_H
