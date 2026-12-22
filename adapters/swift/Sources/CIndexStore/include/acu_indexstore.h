// The Swift adapter's door to the index store: a few C functions that load
// libIndexStore at run time and walk its units, records and occurrences.
//
// The toolchain ships libIndexStore, but not always its header (Xcode ships
// none), so this file declares only what the adapter reads. The library's C
// interface stays stable across toolchains; docs/adapters/swift.md says why
// the adapter loads it with dlopen instead of linking it.

#ifndef ACU_INDEXSTORE_H
#define ACU_INDEXSTORE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/// A string that the index store owns, with its length; it holds no NUL.
typedef struct {
  /// The bytes.
  const char *data;
  /// The number of bytes.
  size_t length;
} acu_str;

/// One symbol as the index store names it: in an occurrence or a relation.
typedef struct {
  /// The symbol's unified symbol resolution (USR).
  acu_str usr;
  /// The symbol's name, such as `borrow(_:for:)`.
  acu_str name;
  /// The index store's symbol kind.
  int kind;
  /// The index store's symbol subkind.
  int subkind;
  /// The index store's symbol properties.
  uint64_t properties;
} acu_symbol;

/// One relation of an occurrence: the related symbol and its roles.
typedef struct {
  /// The related symbol.
  acu_symbol symbol;
  /// The relation's roles, such as calledBy or baseOf.
  uint64_t roles;
} acu_relation;

/// One occurrence of a symbol in a source file.
typedef struct {
  /// The symbol that occurs.
  acu_symbol symbol;
  /// The occurrence's roles, such as definition, reference or call.
  uint64_t roles;
  /// The line, counted from 1.
  unsigned line;
  /// The column in bytes, counted from 1.
  unsigned column;
  /// The relations; valid only during the callback.
  const acu_relation *relations;
  /// The number of relations.
  size_t relation_count;
} acu_occurrence;

/// Receives one unit: its name, its main file and its module.
typedef void (*acu_unit_fn)(void *context, acu_str unit_name, acu_str main_file, acu_str module_name, int is_system, int64_t seconds, int64_t nanoseconds);

/// Receives one record of a unit: its name and the source file it covers.
typedef void (*acu_record_fn)(void *context, acu_str record_name, acu_str file_path);

/// Receives one occurrence of a record.
typedef void (*acu_occurrence_fn)(void *context, const acu_occurrence *occurrence);

/// Loads the library at `library_path` and opens the store at
/// `store_path`. Returns 0 on success; otherwise writes a message to
/// `error`.
int acu_indexstore_open(const char *library_path, const char *store_path, char *error, size_t error_len);

/// Calls `fn` once per unit of the open store. Returns 0 on success.
int acu_indexstore_units(void *context, acu_unit_fn fn);

/// Calls `fn` once per record that a unit depends on. Returns 0 on success.
int acu_indexstore_unit_records(const char *unit_name, void *context, acu_record_fn fn);

/// Calls `fn` once per occurrence of a record. Returns 0 on success.
int acu_indexstore_record_occurrences(const char *record_name, void *context, acu_occurrence_fn fn);

/// Closes the store. The library stays loaded.
void acu_indexstore_close(void);

#ifdef __cplusplus
}
#endif

#endif
