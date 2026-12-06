# Collection values are opaque handles owned by the host runtime. A null handle
# represents an empty collection; updates return the handle to keep.
pub class List<T> {
    # Appends value and returns the collection handle.
    pub func push(value: T) -> List<T> {
        return __runtime_list_push(self, value);
    }

    # Returns the number of elements.
    pub func len() -> usize {
        return __runtime_list_len(self);
    }

    # Reads the element at index.
    pub func get(index: usize) -> T {
        return __runtime_list_get(self, index);
    }

    # Replaces the element at index.
    pub func set(index: usize, value: T) {
        __runtime_list_set(self, index, value);
    }

    # Removes and returns the last element.
    pub func pop() -> T {
        return __runtime_list_pop(self);
    }
}

# Map updates return the handle; get reports a missing key as a runtime error.
pub class Map<K, V> {
    # Inserts or replaces a key and returns the collection handle.
    pub func put(key: K, value: V) -> Map<K, V> {
        return __runtime_map_put(self, key, value);
    }

    # Returns the number of key-value pairs.
    pub func len() -> usize {
        return __runtime_map_len(self);
    }

    # Reports whether key is present.
    pub func contains(key: K) -> bool {
        return __runtime_map_contains(self, key);
    }

    # Returns the value for key; a missing key is a runtime error.
    pub func get(key: K) -> V {
        return __runtime_map_get(self, key);
    }

    # Removes key and reports whether it was present.
    pub func remove(key: K) -> bool {
        return __runtime_map_remove(self, key);
    }
}

priv func __runtime_list_push<T>(list: List<T>, value: T) -> List<T>;
priv func __runtime_list_len<T>(list: List<T>) -> usize;
priv func __runtime_list_get<T>(list: List<T>, index: usize) -> T;
priv func __runtime_list_set<T>(list: List<T>, index: usize, value: T);
priv func __runtime_list_pop<T>(list: List<T>) -> T;

priv func __runtime_map_put<K, V>(
    map: Map<K, V>,
    key: K,
    value: V,
) -> Map<K, V>;
priv func __runtime_map_len<K, V>(map: Map<K, V>) -> usize;
priv func __runtime_map_contains<K, V>(map: Map<K, V>, key: K) -> bool;
priv func __runtime_map_get<K, V>(map: Map<K, V>, key: K) -> V;
priv func __runtime_map_remove<K, V>(map: Map<K, V>, key: K) -> bool;
