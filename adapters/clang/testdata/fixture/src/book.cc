// The vocabulary's functions: comparing, describing and failing.
#include "lending/book.h"

#include <stdexcept>

namespace lending {

int loans_made = 0;

namespace {

/// Puts a title in quotes.
std::string quoted(const std::string& text) { return "\"" + text + "\""; }

}  // namespace

bool Book::operator==(const Book& other) const noexcept { return id == other.id; }

void fail(const char* what) { throw std::logic_error(what); }

std::string describe(const Book& book) {
  LENDING_CHECK(book.id > 0);
  return std::to_string(book.id) + " " + quoted(book.title);
}

std::string describe(const Book& book, const std::string& prefix) { return prefix + describe(book); }

}  // namespace lending
