// The shared part of the stores.
package org.example.lending.store;

import java.util.Optional;

/** Implements the lookups that every store shares. */
public abstract class AbstractStore<K, V extends Comparable<V>> implements Store<K, V> {
    /** Counts the lookups, for tests. */
    protected int lookups;

    /** Finds the value of a key, and counts the lookup. */
    @Override
    public Optional<V> find(K key) {
        lookups++;
        return Optional.ofNullable(get(key));
    }

    /** Returns the value of a key, or {@code null}. */
    protected abstract V get(K key);
}
