// Loads libIndexStore with dlopen and walks the store for the Swift adapter.
// Each function of the library that the adapter calls has a pointer here,
// filled from the library by name; the signatures follow the library's
// indexstore.h, which the toolchain for Linux ships.

#include "acu_indexstore.h"

#include <dlfcn.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/// The library's own string: a pointer and a length.
typedef struct {
  const char *data;
  size_t length;
} is_str;

typedef void *is_store;
typedef void *is_error;
typedef void *is_unit_reader;
typedef void *is_record_reader;
typedef void *is_dependency;
typedef void *is_occurrence;
typedef void *is_symbol;
typedef void *is_relation;

/// The dependency kind of a record, from indexstore.h.
enum { IS_DEPENDENCY_RECORD = 2 };

/// The library's functions that the adapter calls, loaded by name.
static struct {
  const char *(*error_get_description)(is_error);
  void (*error_dispose)(is_error);
  is_store (*store_create)(const char *, is_error *);
  void (*store_dispose)(is_store);
  bool (*store_units_apply_f)(is_store, unsigned, void *, bool (*)(void *, is_str));
  is_unit_reader (*unit_reader_create)(is_store, const char *, is_error *);
  void (*unit_reader_dispose)(is_unit_reader);
  is_str (*unit_reader_get_main_file)(is_unit_reader);
  is_str (*unit_reader_get_module_name)(is_unit_reader);
  bool (*unit_reader_is_system_unit)(is_unit_reader);
  void (*unit_reader_get_modification_time)(is_unit_reader, int64_t *, int64_t *);
  bool (*unit_reader_dependencies_apply_f)(is_unit_reader, void *, bool (*)(void *, is_dependency));
  int (*unit_dependency_get_kind)(is_dependency);
  is_str (*unit_dependency_get_name)(is_dependency);
  is_str (*unit_dependency_get_filepath)(is_dependency);
  is_record_reader (*record_reader_create)(is_store, const char *, is_error *);
  void (*record_reader_dispose)(is_record_reader);
  bool (*record_reader_occurrences_apply_f)(is_record_reader, void *, bool (*)(void *, is_occurrence));
  is_symbol (*occurrence_get_symbol)(is_occurrence);
  uint64_t (*occurrence_get_roles)(is_occurrence);
  void (*occurrence_get_line_col)(is_occurrence, unsigned *, unsigned *);
  bool (*occurrence_relations_apply_f)(is_occurrence, void *, bool (*)(void *, is_relation));
  uint64_t (*symbol_relation_get_roles)(is_relation);
  is_symbol (*symbol_relation_get_symbol)(is_relation);
  int (*symbol_get_kind)(is_symbol);
  int (*symbol_get_subkind)(is_symbol);
  uint64_t (*symbol_get_properties)(is_symbol);
  is_str (*symbol_get_name)(is_symbol);
  is_str (*symbol_get_usr)(is_symbol);
} lib;

/// The library's handle, once loaded.
static void *handle;
/// The open store, or NULL.
static is_store store;

/// Converts the library's string to the adapter's.
static acu_str str(is_str s) {
  acu_str out = {s.data, s.length};
  return out;
}

/// Loads one function by name into a slot; returns false when it is missing.
static bool load(void **slot, const char *name, char *error, size_t error_len) {
  *slot = dlsym(handle, name);
  if (*slot == NULL) {
    snprintf(error, error_len, "the index store library lacks %s", name);
    return false;
  }
  return true;
}

/// Loads one function of the library into its slot in `lib`.
#define LOAD(field) load((void **)&lib.field, "indexstore_" #field, error, error_len)

int acu_indexstore_open(const char *library_path, const char *store_path, char *error, size_t error_len) {
  if (handle == NULL) {
    handle = dlopen(library_path, RTLD_NOW | RTLD_LOCAL);
    if (handle == NULL) {
      const char *why = dlerror();
      snprintf(error, error_len, "cannot load %s (%s)", library_path, why ? why : "no reason given");
      return 1;
    }
    if (!(LOAD(error_get_description) && LOAD(error_dispose) && LOAD(store_create) &&
          LOAD(store_dispose) && LOAD(store_units_apply_f) && LOAD(unit_reader_create) &&
          LOAD(unit_reader_dispose) && LOAD(unit_reader_get_main_file) &&
          LOAD(unit_reader_get_module_name) && LOAD(unit_reader_is_system_unit) &&
          LOAD(unit_reader_get_modification_time) && LOAD(unit_reader_dependencies_apply_f) &&
          LOAD(unit_dependency_get_kind) && LOAD(unit_dependency_get_name) &&
          LOAD(unit_dependency_get_filepath) && LOAD(record_reader_create) &&
          LOAD(record_reader_dispose) && LOAD(record_reader_occurrences_apply_f) &&
          LOAD(occurrence_get_symbol) && LOAD(occurrence_get_roles) &&
          LOAD(occurrence_get_line_col) && LOAD(occurrence_relations_apply_f) &&
          LOAD(symbol_relation_get_roles) && LOAD(symbol_relation_get_symbol) &&
          LOAD(symbol_get_kind) && LOAD(symbol_get_subkind) && LOAD(symbol_get_properties) &&
          LOAD(symbol_get_name) && LOAD(symbol_get_usr))) {
      dlclose(handle);
      handle = NULL;
      return 1;
    }
  }
  is_error err = NULL;
  store = lib.store_create(store_path, &err);
  if (store == NULL) {
    snprintf(error, error_len, "cannot open the index store %s (%s)", store_path,
             err ? lib.error_get_description(err) : "no reason given");
    if (err) lib.error_dispose(err);
    return 1;
  }
  return 0;
}

void acu_indexstore_close(void) {
  if (store != NULL) {
    lib.store_dispose(store);
    store = NULL;
  }
}

/// Carries the caller's callback through the library's unit walk.
struct unit_walk {
  void *context;
  acu_unit_fn fn;
};

/// Reads one unit and passes its facts to the caller.
static bool on_unit(void *ctx, is_str name) {
  struct unit_walk *walk = ctx;
  char *cname = strndup(name.data, name.length);
  is_error err = NULL;
  is_unit_reader reader = lib.unit_reader_create(store, cname, &err);
  if (reader != NULL) {
    int64_t seconds = 0, nanoseconds = 0;
    lib.unit_reader_get_modification_time(reader, &seconds, &nanoseconds);
    walk->fn(walk->context, str(name), str(lib.unit_reader_get_main_file(reader)),
             str(lib.unit_reader_get_module_name(reader)), lib.unit_reader_is_system_unit(reader) ? 1 : 0,
             seconds, nanoseconds);
    lib.unit_reader_dispose(reader);
  } else if (err) {
    lib.error_dispose(err);
  }
  free(cname);
  return true;
}

int acu_indexstore_units(void *context, acu_unit_fn fn) {
  struct unit_walk walk = {context, fn};
  return lib.store_units_apply_f(store, 1, &walk, on_unit) ? 0 : 1;
}

/// Carries the caller's callback through a unit's dependencies.
struct record_walk {
  void *context;
  acu_record_fn fn;
};

/// Passes one dependency to the caller when it names a record.
static bool on_dependency(void *ctx, is_dependency dep) {
  struct record_walk *walk = ctx;
  if (lib.unit_dependency_get_kind(dep) == IS_DEPENDENCY_RECORD) {
    walk->fn(walk->context, str(lib.unit_dependency_get_name(dep)), str(lib.unit_dependency_get_filepath(dep)));
  }
  return true;
}

int acu_indexstore_unit_records(const char *unit_name, void *context, acu_record_fn fn) {
  is_error err = NULL;
  is_unit_reader reader = lib.unit_reader_create(store, unit_name, &err);
  if (reader == NULL) {
    if (err) lib.error_dispose(err);
    return 1;
  }
  struct record_walk walk = {context, fn};
  bool ok = lib.unit_reader_dependencies_apply_f(reader, &walk, on_dependency);
  lib.unit_reader_dispose(reader);
  return ok ? 0 : 1;
}

/// Fills an `acu_symbol` from the library's symbol.
static acu_symbol symbol_of(is_symbol sym) {
  acu_symbol out;
  out.usr = str(lib.symbol_get_usr(sym));
  out.name = str(lib.symbol_get_name(sym));
  out.kind = lib.symbol_get_kind(sym);
  out.subkind = lib.symbol_get_subkind(sym);
  out.properties = lib.symbol_get_properties(sym);
  return out;
}

/// Collects the relations of one occurrence in a growing array.
struct relations {
  acu_relation *items;
  size_t count;
  size_t cap;
};

/// Appends one relation to the array.
static bool on_relation(void *ctx, is_relation rel) {
  struct relations *rels = ctx;
  if (rels->count == rels->cap) {
    size_t cap = rels->cap ? rels->cap * 2 : 8;
    acu_relation *items = realloc(rels->items, cap * sizeof(acu_relation));
    if (items == NULL) return false;
    rels->items = items;
    rels->cap = cap;
  }
  rels->items[rels->count].symbol = symbol_of(lib.symbol_relation_get_symbol(rel));
  rels->items[rels->count].roles = lib.symbol_relation_get_roles(rel);
  rels->count++;
  return true;
}

/// Carries the caller's callback and a reused relation array through a record.
struct occurrence_walk {
  void *context;
  acu_occurrence_fn fn;
  struct relations rels;
};

/// Passes one occurrence, with its relations, to the caller.
static bool on_occurrence(void *ctx, is_occurrence occ) {
  struct occurrence_walk *walk = ctx;
  walk->rels.count = 0;
  lib.occurrence_relations_apply_f(occ, &walk->rels, on_relation);
  acu_occurrence out;
  out.symbol = symbol_of(lib.occurrence_get_symbol(occ));
  out.roles = lib.occurrence_get_roles(occ);
  lib.occurrence_get_line_col(occ, &out.line, &out.column);
  out.relations = walk->rels.items;
  out.relation_count = walk->rels.count;
  walk->fn(walk->context, &out);
  return true;
}

int acu_indexstore_record_occurrences(const char *record_name, void *context, acu_occurrence_fn fn) {
  is_error err = NULL;
  is_record_reader reader = lib.record_reader_create(store, record_name, &err);
  if (reader == NULL) {
    if (err) lib.error_dispose(err);
    return 1;
  }
  struct occurrence_walk walk = {context, fn, {NULL, 0, 0}};
  bool ok = lib.record_reader_occurrences_apply_f(reader, &walk, on_occurrence);
  free(walk.rels.items);
  lib.record_reader_dispose(reader);
  return ok ? 0 : 1;
}
