// A store in memory.
package org.example.lending.store;

import java.util.*;

/** Keeps values in a map in memory; it forgets them when the program ends. */
public final class MemoryStore<K, V extends Comparable<V>> extends AbstractStore<K, V> {
    /** The values by key. */
    private final Map<K, V> values = new HashMap<>();

    @Override
    protected V get(K key) {
        return values.get(key);
    }

    @Override
    public void save(K key, V value) {
        values.put(key, value);
    }

    @Override
    public List<V> all() {
        return new ArrayList<>(values.values());
    }
}
