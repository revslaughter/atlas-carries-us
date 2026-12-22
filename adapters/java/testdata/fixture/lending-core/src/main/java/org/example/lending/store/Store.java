// The storage contract of the library.
package org.example.lending.store;

import java.util.List;
import java.util.Optional;

/// Keeps values by key.
///
/// A store:
///
/// 1. finds one value by its key;
/// 2. saves a value, replacing an older one;
/// 3. lists every value.
///
/// The [org.example.lending.Library] reads books through it. See
/// [the guide](https://example.org/store) for *more*.
///
/// @param <K> the key's type
/// @param <V> the value's type
public interface Store<K, V extends Comparable<V>> {
    /// Finds the value of a key.
    ///
    /// @param key the key
    /// @return the value, or nothing
    Optional<V> find(K key);

    /// Saves a value under a key.
    ///
    /// @param key the key
    /// @param value the value
    void save(K key, V value);

    /// Lists every value, in no order.
    ///
    /// @return the values
    List<V> all();
}
