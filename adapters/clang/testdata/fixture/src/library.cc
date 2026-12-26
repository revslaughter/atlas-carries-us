// The lending rules, written out.
#include "lending/library.h"

#include <algorithm>

#include "lending/memory_store.h"

namespace lending {

/// Says whether a member may take one more book.
static bool may_borrow(const std::vector<Loan>& loans, MemberId member) {
  auto held = std::count_if(loans.begin(), loans.end(), [&](const Loan& l) { return l.member == member; });
  return held < kMaxLoans;
}

Library::Library(Store& store) : store_(store) {}

Library::~Library() = default;

Loan Library::borrow(BookId id, MemberId member) {
  auto book = find(id);
  if (!book) throw Refusal{id, "no such book"};
  if (!may_borrow(loans_, member)) throw Refusal{id, "too many loans"};
  Loan loan{id, member};
  loans_.push_back(loan);
  ++loans_made;
#if LENDING_WITH_AUDIT
  cache_.put(id, *book);
#else
  audit_skipped(id);
#endif
  return loan;
}

void Library::give_back(const Loan& loan) {
  loans_.erase(std::remove_if(loans_.begin(), loans_.end(), [&](const Loan& l) { return l.book == loan.book; }), loans_.end());
}

std::optional<Book> Library::find(BookId id) const {
  if (auto hit = cache_.get(id)) return hit;
  return store_.find(id);
}

std::optional<Book> Library::find(const std::string& title) const {
  for (const Book& book : store_.all()) {
    if (book.title == title) return book;
  }
  return std::nullopt;
}

Library::operator bool() const { return !loans_.empty(); }

std::unique_ptr<Library> Library::in_memory() {
  static MemoryStore store;
  return std::make_unique<Library>(store);
}

std::ostream& operator<<(std::ostream& out, const Library& library) {
  return out << "library with " << library.open_loans() << " open loans";
}

int total_loans(const std::vector<const Library*>& libraries) {
  int total = 0;
  for (const Library* library : libraries) total += library->open_loans();
  return total;
}

}  // namespace lending
