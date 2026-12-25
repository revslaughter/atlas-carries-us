// The marks on the spines. Only the library's own files include this header.
#pragma once

#include <string>

namespace lending {

/// The mark on a book's spine.
struct ShelfMark {
  int number;  ///< The number on the mark.

  /// Returns the text of the mark. Größe zählt nicht.
  std::string shelf_mark() const { return "#" + std::to_string(number); }
  /// Returns how many characters the mark takes.
  int width() const { return static_cast<int>(shelf_mark().size()); }
};

}  // namespace lending
