// The store in memory.
#include "lending/memory_store.h"

namespace lending {

int MemoryStore::made_ = 0;

MemoryStore::MemoryStore(const std::vector<Book>& books) {
  ++made_;
  for (const Book& book : books) save(book);
}

std::optional<Book> MemoryStore::find(BookId id) const {
  auto it = books_.find(id);
  if (it == books_.end()) return std::nullopt;
  return it->second;
}

void MemoryStore::save(const Book& book) { books_[book.id] = book; }

std::vector<Book> MemoryStore::all() const {
  std::vector<Book> out;
  for (const auto& entry : books_) out.push_back(entry.second);
  return out;
}

int MemoryStore::count() { return made_; }

}  // namespace lending
