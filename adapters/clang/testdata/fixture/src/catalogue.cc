// The catalogue's searches.
#include "lending/catalogue.h"

#include <algorithm>

#include "shelf_mark.h"

namespace lending {

Catalogue& Catalogue::add(Book book) {
  push_back(std::move(book));
  return *this;
}

std::vector<Book> Catalogue::search(Filter filter) const {
  std::vector<Book> out;
  for (const Book& book : *this) {
    if (filter(book)) out.push_back(book);
  }
  return out;
}

std::vector<Book> Catalogue::search(const std::function<bool(const Book&)>& filter, int limit) const {
  std::vector<Book> out;
  for (const Book& book : *this) {
    if (filter(book) && static_cast<int>(out.size()) < limit) out.push_back(book);
  }
  return out;
}

void Catalogue::sort() { std::sort(begin(), end(), *this); }

int half(int books) { return books / 2; }

long half(long loans) { return loans / 2; }

/// Tells fiction from the rest.
static bool is_fiction(const Book& book) { return book.genre == Genre::fiction; }

/// Lists the fiction of a catalogue.
std::vector<Book> fiction_of(const Catalogue& catalogue) { return catalogue.search(is_fiction); }

/// Counts the books of a catalogue, and their marks.
int count_marks(const Catalogue& catalogue) {
  int total = 0;
  catalogue.visit([&](const Book& book) { total += ShelfMark{book.id}.width(); });
  return half(total);
}

}  // namespace lending
