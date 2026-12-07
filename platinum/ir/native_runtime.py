"""Native linking and runtime support for compiled Platinum executables."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from platinum.diagnostics import Diagnostic
from platinum.ir.ffi import (
    ForeignFunctionError,
    referenced_foreign_functions,
    validate_c_abi_function,
    validate_library_search_paths,
)
from platinum.ir.llvm_backend import emit_object
from platinum.ir.module import IrFunction, IrModule, IrType, IrValue
from platinum.ir.runtime_symbols import (
    debug_print_symbol,
    referenced_external_functions,
    runtime_function_kind,
)


class NativeLinkError(RuntimeError):
    """Raised when a standalone native executable cannot be linked."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic or Diagnostic(message, code="E4000")


_C_TYPES = {
    "i8": "int8_t",
    "i16": "int16_t",
    "i32": "int32_t",
    "i64": "int64_t",
    "u8": "uint8_t",
    "u16": "uint16_t",
    "u32": "uint32_t",
    "u64": "uint64_t",
}

_C_RUNTIME = r"""
#define _CRT_SECURE_NO_WARNINGS
#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

typedef struct {
    size_t length;
    size_t capacity;
    size_t item_size;
    unsigned char *items;
} PlatinumList;

typedef uint64_t (*PlatinumHashKey)(const void *);
typedef int (*PlatinumEqualKey)(const void *, const void *);

typedef struct {
    uint64_t hash;
    unsigned char *key;
    unsigned char *value;
} PlatinumMapEntry;

typedef struct {
    size_t length;
    size_t capacity;
    size_t key_size;
    size_t value_size;
    PlatinumMapEntry *entries;
} PlatinumMap;

static void platinum_runtime_error(const char *message) {
    fprintf(stderr, "Platinum runtime error: %s\n", message);
    fflush(stderr);
    exit(EXIT_FAILURE);
}

static uint64_t platinum_hash_bytes(const unsigned char *bytes, size_t length) {
    uint64_t hash = UINT64_C(14695981039346656037);
    size_t index;
    for (index = 0; index < length; ++index) {
        hash ^= bytes[index];
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

static uint64_t platinum_hash_string_key(const void *raw_key) {
    const char *key;
    memcpy(&key, raw_key, sizeof(key));
    if (key == NULL) {
        return UINT64_C(0);
    }
    return platinum_hash_bytes((const unsigned char *)key, strlen(key));
}

static int platinum_equal_string_key(const void *left, const void *right) {
    const char *left_key;
    const char *right_key;
    memcpy(&left_key, left, sizeof(left_key));
    memcpy(&right_key, right, sizeof(right_key));
    if (left_key == NULL || right_key == NULL) {
        return left_key == right_key;
    }
    return strcmp(left_key, right_key) == 0;
}

static void *platinum_list_push(
    void *handle,
    const void *value,
    size_t item_size
) {
    PlatinumList *list = (PlatinumList *)handle;
    size_t capacity;
    unsigned char *items;

    if (item_size == 0) {
        platinum_runtime_error("List element has zero size");
    }
    if (list == NULL) {
        list = (PlatinumList *)calloc(1, sizeof(*list));
        if (list == NULL) {
            platinum_runtime_error("could not allocate List");
        }
        list->item_size = item_size;
    } else if (list->item_size != item_size) {
        platinum_runtime_error("List element type does not match its handle");
    }
    if (list->length == list->capacity) {
        if (list->capacity > SIZE_MAX / 2) {
            platinum_runtime_error("List is too large");
        }
        capacity = list->capacity == 0 ? 4 : list->capacity * 2;
        if (capacity > SIZE_MAX / item_size) {
            platinum_runtime_error("List is too large");
        }
        items = (unsigned char *)realloc(
            list->items,
            capacity * item_size
        );
        if (items == NULL) {
            platinum_runtime_error("could not grow List");
        }
        list->items = items;
        list->capacity = capacity;
    }
    memcpy(list->items + list->length * item_size, value, item_size);
    ++list->length;
    return list;
}

static size_t platinum_list_len(void *handle) {
    PlatinumList *list = (PlatinumList *)handle;
    return list == NULL ? 0 : list->length;
}

static void platinum_list_get(
    void *handle,
    size_t index,
    void *result,
    size_t item_size
) {
    PlatinumList *list = (PlatinumList *)handle;
    if (list == NULL || index >= list->length) {
        platinum_runtime_error("List index out of range");
    }
    if (list->item_size != item_size) {
        platinum_runtime_error("List element type does not match its handle");
    }
    memcpy(result, list->items + index * item_size, item_size);
}

static void platinum_list_set(
    void *handle,
    size_t index,
    const void *value,
    size_t item_size
) {
    PlatinumList *list = (PlatinumList *)handle;
    if (list == NULL || index >= list->length) {
        platinum_runtime_error("List index out of range");
    }
    if (list->item_size != item_size) {
        platinum_runtime_error("List element type does not match its handle");
    }
    memcpy(list->items + index * item_size, value, item_size);
}

static void platinum_list_pop(
    void *handle,
    void *result,
    size_t item_size
) {
    PlatinumList *list = (PlatinumList *)handle;
    if (list == NULL || list->length == 0) {
        platinum_runtime_error("pop from empty List");
    }
    if (list->item_size != item_size) {
        platinum_runtime_error("List element type does not match its handle");
    }
    --list->length;
    memcpy(result, list->items + list->length * item_size, item_size);
}

static PlatinumMap *platinum_map_for_put(
    void *handle,
    size_t key_size,
    size_t value_size
) {
    PlatinumMap *map = (PlatinumMap *)handle;
    if (key_size == 0 || value_size == 0) {
        platinum_runtime_error("Map key or value has zero size");
    }
    if (map == NULL) {
        map = (PlatinumMap *)calloc(1, sizeof(*map));
        if (map == NULL) {
            platinum_runtime_error("could not allocate Map");
        }
        map->key_size = key_size;
        map->value_size = value_size;
    } else if (map->key_size != key_size || map->value_size != value_size) {
        platinum_runtime_error("Map types do not match its handle");
    }
    return map;
}

static size_t platinum_map_find(
    PlatinumMap *map,
    const void *key,
    size_t key_size,
    PlatinumHashKey hash_key,
    PlatinumEqualKey equal_key
) {
    uint64_t hash;
    size_t index;
    if (map == NULL) {
        return SIZE_MAX;
    }
    if (map->key_size != key_size) {
        platinum_runtime_error("Map key type does not match its handle");
    }
    hash = hash_key(key);
    for (index = 0; index < map->length; ++index) {
        PlatinumMapEntry *entry = &map->entries[index];
        if (entry->hash == hash && equal_key(entry->key, key)) {
            return index;
        }
    }
    return SIZE_MAX;
}

static void *platinum_map_put(
    void *handle,
    const void *key,
    size_t key_size,
    const void *value,
    size_t value_size,
    PlatinumHashKey hash_key,
    PlatinumEqualKey equal_key
) {
    PlatinumMap *map = platinum_map_for_put(handle, key_size, value_size);
    size_t index = platinum_map_find(
        map,
        key,
        key_size,
        hash_key,
        equal_key
    );
    unsigned char *key_copy;
    unsigned char *value_copy;

    if (index != SIZE_MAX) {
        memcpy(map->entries[index].value, value, value_size);
        return map;
    }
    if (map->length == map->capacity) {
        size_t capacity;
        PlatinumMapEntry *entries;
        if (map->capacity > SIZE_MAX / 2) {
            platinum_runtime_error("Map is too large");
        }
        capacity = map->capacity == 0 ? 4 : map->capacity * 2;
        if (capacity > SIZE_MAX / sizeof(*entries)) {
            platinum_runtime_error("Map is too large");
        }
        entries = (PlatinumMapEntry *)realloc(
            map->entries,
            capacity * sizeof(*entries)
        );
        if (entries == NULL) {
            platinum_runtime_error("could not grow Map");
        }
        map->entries = entries;
        map->capacity = capacity;
    }
    key_copy = (unsigned char *)malloc(key_size);
    value_copy = (unsigned char *)malloc(value_size);
    if (key_copy == NULL || value_copy == NULL) {
        free(key_copy);
        free(value_copy);
        platinum_runtime_error("could not allocate Map entry");
    }
    memcpy(key_copy, key, key_size);
    memcpy(value_copy, value, value_size);
    map->entries[map->length].hash = hash_key(key);
    map->entries[map->length].key = key_copy;
    map->entries[map->length].value = value_copy;
    ++map->length;
    return map;
}

static size_t platinum_map_len(void *handle) {
    PlatinumMap *map = (PlatinumMap *)handle;
    return map == NULL ? 0 : map->length;
}

static int platinum_map_contains(
    void *handle,
    const void *key,
    size_t key_size,
    PlatinumHashKey hash_key,
    PlatinumEqualKey equal_key
) {
    return platinum_map_find(
        (PlatinumMap *)handle,
        key,
        key_size,
        hash_key,
        equal_key
    ) != SIZE_MAX;
}

static void platinum_map_get(
    void *handle,
    const void *key,
    size_t key_size,
    void *result,
    size_t value_size,
    PlatinumHashKey hash_key,
    PlatinumEqualKey equal_key
) {
    PlatinumMap *map = (PlatinumMap *)handle;
    size_t index = platinum_map_find(
        map,
        key,
        key_size,
        hash_key,
        equal_key
    );
    if (index == SIZE_MAX) {
        platinum_runtime_error("Map has no key");
    }
    if (map->value_size != value_size) {
        platinum_runtime_error("Map value type does not match its handle");
    }
    memcpy(result, map->entries[index].value, value_size);
}

static int platinum_map_remove(
    void *handle,
    const void *key,
    size_t key_size,
    PlatinumHashKey hash_key,
    PlatinumEqualKey equal_key
) {
    PlatinumMap *map = (PlatinumMap *)handle;
    size_t index = platinum_map_find(
        map,
        key,
        key_size,
        hash_key,
        equal_key
    );
    if (index == SIZE_MAX) {
        return 0;
    }
    free(map->entries[index].key);
    free(map->entries[index].value);
    --map->length;
    if (index != map->length) {
        map->entries[index] = map->entries[map->length];
    }
    return 1;
}

static char *platinum_read_line(void) {
    size_t capacity = 128;
    size_t length = 0;
    char *line = (char *)malloc(capacity);
    int character;
    if (line == NULL) {
        platinum_runtime_error("could not allocate input line");
    }
    while ((character = fgetc(stdin)) != EOF && character != '\n') {
        if (length + 1 >= capacity) {
            size_t new_capacity;
            char *new_line;
            if (capacity > SIZE_MAX / 2) {
                free(line);
                platinum_runtime_error("input line is too large");
            }
            new_capacity = capacity * 2;
            new_line = (char *)realloc(line, new_capacity);
            if (new_line == NULL) {
                free(line);
                platinum_runtime_error("could not grow input line");
            }
            line = new_line;
            capacity = new_capacity;
        }
        line[length++] = (char)character;
    }
    if (length > 0 && line[length - 1] == '\r') {
        --length;
    }
    line[length] = '\0';
    return line;
}

static char *platinum_read_file(const char *path) {
    FILE *file;
    long file_length;
    size_t length;
    size_t bytes_read;
    char *contents;

    if (path == NULL) {
        platinum_runtime_error("file path must not be null");
    }
    file = fopen(path, "rb");
    if (file == NULL) {
        platinum_runtime_error("could not open file for reading");
    }
    if (fseek(file, 0, SEEK_END) != 0) {
        fclose(file);
        platinum_runtime_error("could not seek to the end of the file");
    }
    file_length = ftell(file);
    if (file_length < 0 || (uintmax_t)file_length >= (uintmax_t)SIZE_MAX) {
        fclose(file);
        platinum_runtime_error("file is too large to read");
    }
    if (fseek(file, 0, SEEK_SET) != 0) {
        fclose(file);
        platinum_runtime_error("could not seek to the start of the file");
    }

    length = (size_t)file_length;
    contents = (char *)malloc(length + 1);
    if (contents == NULL) {
        fclose(file);
        platinum_runtime_error("could not allocate file contents");
    }
    bytes_read = fread(contents, 1, length, file);
    if (bytes_read != length || ferror(file)) {
        free(contents);
        fclose(file);
        platinum_runtime_error("could not read file contents");
    }
    if (fclose(file) != 0) {
        free(contents);
        platinum_runtime_error("could not close file after reading");
    }
    if (memchr(contents, '\0', length) != NULL) {
        free(contents);
        platinum_runtime_error("file contains an embedded NUL byte");
    }
    contents[length] = '\0';
    return contents;
}

static void platinum_write_file(const char *path, const char *contents) {
    FILE *file;
    size_t length;

    if (path == NULL || contents == NULL) {
        platinum_runtime_error("file path and contents must not be null");
    }
    file = fopen(path, "wb");
    if (file == NULL) {
        platinum_runtime_error("could not open file for writing");
    }
    length = strlen(contents);
    if (fwrite(contents, 1, length, file) != length) {
        fclose(file);
        platinum_runtime_error("could not write file contents");
    }
    if (fclose(file) != 0) {
        platinum_runtime_error("could not close file after writing");
    }
}

static int platinum_is_path_separator(char value) {
#ifdef _WIN32
    return value == '/' || value == '\\';
#else
    return value == '/';
#endif
}

static int platinum_is_absolute_path(const char *path) {
    if (path[0] == '/' || path[0] == '\\') {
        return 1;
    }
#ifdef _WIN32
    return ((path[0] >= 'A' && path[0] <= 'Z') ||
            (path[0] >= 'a' && path[0] <= 'z')) &&
           path[1] == ':';
#else
    return 0;
#endif
}

static char *platinum_copy_path_range(const char *path, size_t length) {
    char *result = (char *)malloc(length + 1);
    if (result == NULL) {
        platinum_runtime_error("could not allocate path");
    }
    memcpy(result, path, length);
    result[length] = '\0';
    return result;
}

static char *platinum_path_join(const char *left, const char *right) {
    size_t left_length;
    size_t right_length;
    int needs_separator;
    char *result;

    if (left == NULL || right == NULL) {
        platinum_runtime_error("path arguments must not be null");
    }
    if (platinum_is_absolute_path(right)) {
        return platinum_copy_path_range(right, strlen(right));
    }
    left_length = strlen(left);
    right_length = strlen(right);
    needs_separator = left_length > 0 &&
        !platinum_is_path_separator(left[left_length - 1]);
    if (left_length > SIZE_MAX - right_length - (size_t)needs_separator - 1) {
        platinum_runtime_error("joined path is too large");
    }
    result = (char *)malloc(
        left_length + right_length + (size_t)needs_separator + 1
    );
    if (result == NULL) {
        platinum_runtime_error("could not allocate joined path");
    }
    memcpy(result, left, left_length);
    if (needs_separator) {
#ifdef _WIN32
        result[left_length++] = '\\';
#else
        result[left_length++] = '/';
#endif
    }
    memcpy(result + left_length, right, right_length);
    result[left_length + right_length] = '\0';
    return result;
}

static char *platinum_path_parent(const char *path) {
    size_t length;
    size_t original_length;
    size_t index;

    if (path == NULL) {
        platinum_runtime_error("path must not be null");
    }
    original_length = strlen(path);
    length = original_length;
    while (length > 1 && platinum_is_path_separator(path[length - 1])) {
        --length;
    }
#ifdef _WIN32
    if (length == 3 && path[1] == ':' &&
        platinum_is_path_separator(path[2]) && original_length >= length) {
        return platinum_copy_path_range(path, length);
    }
#endif
    if (length < original_length) {
        return platinum_copy_path_range(path, length);
    }
    index = length;
    while (index > 0 && !platinum_is_path_separator(path[index - 1])) {
        --index;
    }
    if (index == 0) {
        return platinum_copy_path_range(".", 1);
    }
#ifdef _WIN32
    if (index == 3 && path[1] == ':' &&
        platinum_is_path_separator(path[2])) {
        return platinum_copy_path_range(path, index);
    }
#endif
    if (index == 1) {
        return platinum_copy_path_range(path, 1);
    }
    return platinum_copy_path_range(path, index - 1);
}

static char *platinum_path_filename(const char *path) {
    size_t length;
    size_t start;

    if (path == NULL) {
        platinum_runtime_error("path must not be null");
    }
    length = strlen(path);
    if (length > 0 && platinum_is_path_separator(path[length - 1])) {
        return platinum_copy_path_range("", 0);
    }
    start = length;
    while (start > 0 && !platinum_is_path_separator(path[start - 1])) {
        --start;
    }
    return platinum_copy_path_range(path + start, length - start);
}

static char *platinum_path_module_file(const char *module) {
    size_t length;
    size_t index;
    size_t output_length = 0;
    char *result;

    if (module == NULL || module[0] == '\0') {
        platinum_runtime_error("module path must not be empty");
    }
    length = strlen(module);
    if (length > SIZE_MAX - sizeof(".pl")) {
        platinum_runtime_error("module path is too large");
    }
    result = (char *)malloc(length + sizeof(".pl"));
    if (result == NULL) {
        platinum_runtime_error("could not allocate module path");
    }
    for (index = 0; index < length; ++index) {
        if (module[index] == ':' && index + 1 < length &&
            module[index + 1] == ':') {
            if (output_length == 0 ||
                platinum_is_path_separator(result[output_length - 1])) {
                free(result);
                platinum_runtime_error("invalid module path");
            }
#ifdef _WIN32
            result[output_length++] = '\\';
#else
            result[output_length++] = '/';
#endif
            ++index;
        } else {
            if (module[index] == ':' || module[index] == '/' ||
                module[index] == '\\' || module[index] == '.') {
                free(result);
                platinum_runtime_error("invalid module path");
            }
            result[output_length++] = module[index];
        }
    }
    if (output_length == 0 || result[output_length - 1] == '\\' ||
        result[output_length - 1] == '/') {
        free(result);
        platinum_runtime_error("invalid module path");
    }
    memcpy(result + output_length, ".pl", sizeof(".pl"));
    return result;
}

static int platinum_path_exists(const char *path) {
    struct stat status;
    if (path == NULL) {
        platinum_runtime_error("path must not be null");
    }
    return stat(path, &status) == 0;
}

static size_t platinum_string_byte_length(const char *value) {
    if (value == NULL) {
        platinum_runtime_error("string value must not be null");
    }
    return strlen(value);
}

static char *platinum_string_slice(
    const char *value,
    size_t start,
    size_t length
) {
    size_t value_length;
    char *result;

    if (value == NULL) {
        platinum_runtime_error("string value must not be null");
    }
    value_length = strlen(value);
    if (start > value_length || length > value_length - start) {
        platinum_runtime_error("string slice range is out of bounds");
    }
    result = (char *)malloc(length + 1);
    if (result == NULL) {
        platinum_runtime_error("could not allocate string slice");
    }
    memcpy(result, value + start, length);
    result[length] = '\0';
    return result;
}

static char *platinum_string_concat(const char *left, const char *right) {
    size_t left_length;
    size_t right_length;
    size_t result_length;
    char *result;

    if (left == NULL || right == NULL) {
        platinum_runtime_error("string values must not be null");
    }
    left_length = strlen(left);
    right_length = strlen(right);
    if (
        right_length == SIZE_MAX
        || left_length > SIZE_MAX - right_length - 1
    ) {
        platinum_runtime_error("concatenated string is too large");
    }
    result_length = left_length + right_length;
    result = (char *)malloc(result_length + 1);
    if (result == NULL) {
        platinum_runtime_error("could not allocate concatenated string");
    }
    memcpy(result, left, left_length);
    memcpy(result + left_length, right, right_length);
    result[result_length] = '\0';
    return result;
}

static char *platinum_format_string(
    const char *template_text,
    const char *value_text
) {
    const char *template_value = template_text == NULL ? "" : template_text;
    const char *rendered = value_text == NULL ? "" : value_text;
    const char *marker = strstr(template_value, "{}");
    size_t template_length = strlen(template_value);
    size_t value_length = strlen(rendered);
    size_t prefix_length = marker == NULL
        ? template_length
        : (size_t)(marker - template_value);
    size_t suffix_length = marker == NULL
        ? 0
        : strlen(marker + 2);
    size_t result_length;
    char *result;

    if (
        prefix_length > SIZE_MAX - value_length
        || prefix_length + value_length > SIZE_MAX - suffix_length - 1
    ) {
        platinum_runtime_error("formatted string is too large");
    }
    result_length = prefix_length + value_length + suffix_length;
    result = (char *)malloc(result_length + 1);
    if (result == NULL) {
        platinum_runtime_error("could not allocate formatted string");
    }
    memcpy(result, template_value, prefix_length);
    memcpy(result + prefix_length, rendered, value_length);
    if (suffix_length > 0) {
        memcpy(
            result + prefix_length + value_length,
            marker + 2,
            suffix_length
        );
    }
    result[result_length] = '\0';
    return result;
}

static void platinum_encode_char(uint32_t value, char output[5]) {
    if (
        value > UINT32_C(0x10ffff)
        || (value >= UINT32_C(0xd800) && value <= UINT32_C(0xdfff))
    ) {
        platinum_runtime_error("invalid Unicode character");
    }
    if (value <= UINT32_C(0x7f)) {
        output[0] = (char)value;
        output[1] = '\0';
    } else if (value <= UINT32_C(0x7ff)) {
        output[0] = (char)(UINT32_C(0xc0) | (value >> 6));
        output[1] = (char)(UINT32_C(0x80) | (value & UINT32_C(0x3f)));
        output[2] = '\0';
    } else if (value <= UINT32_C(0xffff)) {
        output[0] = (char)(UINT32_C(0xe0) | (value >> 12));
        output[1] = (char)(UINT32_C(0x80) | ((value >> 6) & UINT32_C(0x3f)));
        output[2] = (char)(UINT32_C(0x80) | (value & UINT32_C(0x3f)));
        output[3] = '\0';
    } else {
        output[0] = (char)(UINT32_C(0xf0) | (value >> 18));
        output[1] = (char)(UINT32_C(0x80) | ((value >> 12) & UINT32_C(0x3f)));
        output[2] = (char)(UINT32_C(0x80) | ((value >> 6) & UINT32_C(0x3f)));
        output[3] = (char)(UINT32_C(0x80) | (value & UINT32_C(0x3f)));
        output[4] = '\0';
    }
}
"""


def _resolve_type(
    type_: IrType,
    module: IrModule,
    resolving: tuple[str, ...] = (),
) -> IrType:
    if type_.kind != "named" or type_.arguments:
        return type_
    if type_.name in resolving:
        cycle = " -> ".join((*resolving, type_.name))
        raise NativeLinkError(f"recursive runtime type alias cycle: {cycle}")
    declaration = module.types.get(type_.name)
    if declaration is None:
        return type_
    if declaration.kind in ("struct", "enum") and declaration.name == type_.name:
        return declaration
    return _resolve_type(declaration, module, (*resolving, type_.name))


def _is_named_type(type_: IrType, name: str, module: IrModule) -> bool:
    resolved = _resolve_type(type_, module)
    return resolved.kind == "named" and resolved.name == name


def _is_void(type_: IrType, module: IrModule) -> bool:
    resolved = _resolve_type(type_, module)
    return resolved.kind == "void" or (
        resolved.kind == "named" and resolved.name == "void"
    )


def _is_string(type_: IrType, module: IrModule) -> bool:
    return _is_named_type(type_, "std::string", module)


def _is_byte_pointer(type_: IrType, module: IrModule) -> bool:
    resolved = _resolve_type(type_, module)
    return (
        resolved.kind == "ptr"
        and len(resolved.arguments) == 1
        and _is_named_type(resolved.arguments[0], "u8", module)
    )


def _is_argv_type(type_: IrType, module: IrModule) -> bool:
    resolved = _resolve_type(type_, module)
    if resolved.kind != "ptr" or len(resolved.arguments) != 1:
        return False
    string_pointer = _resolve_type(resolved.arguments[0], module)
    return (
        string_pointer.kind == "ptr"
        and len(string_pointer.arguments) == 1
        and _is_named_type(string_pointer.arguments[0], "u8", module)
    )


def _same_type(left: IrType, right: IrType, module: IrModule) -> bool:
    return _resolve_type(left, module) == _resolve_type(right, module)


def _c_type(type_: IrType, module: IrModule) -> str:
    resolved = _resolve_type(type_, module)
    if _is_void(resolved, module):
        return "void"
    if resolved.kind in ("ptr", "func"):
        return "void *"
    if resolved.kind == "enum":
        return "int32_t"
    if resolved.kind != "named":
        raise NativeLinkError(
            f"native runtime does not support values of type '{type_}'"
        )
    if resolved.arguments:
        return "void *"
    if resolved.name in _C_TYPES:
        return _C_TYPES[resolved.name]
    if resolved.name == "bool":
        return "_Bool"
    if resolved.name == "char":
        return "int32_t"
    if resolved.name == "usize":
        return "size_t"
    if resolved.name == "isize":
        return "intptr_t"
    if resolved.name in ("std::string", "null"):
        return "char *" if resolved.name == "std::string" else "void *"
    if resolved.name == "f32":
        return "float"
    if resolved.name == "f64":
        return "double"
    if resolved.name == "f16":
        raise NativeLinkError("native runtime does not support f16 values")
    raise NativeLinkError(
        f"native runtime does not support values of type '{type_}'"
    )


def _collection_arguments(
    type_: IrType,
    name: str,
    arity: int,
    module: IrModule,
    function_name: str,
) -> tuple[IrType, ...]:
    resolved = _resolve_type(type_, module)
    accepted_names = {name, f"std::collections::{name}"}
    if (
        resolved.kind != "named"
        or resolved.name not in accepted_names
        or len(resolved.arguments) != arity
    ):
        raise NativeLinkError(
            f"invalid standard-library signature for '{function_name}'"
        )
    return resolved.arguments


def _emit_print_value(
    type_: IrType,
    expression: str,
    module: IrModule,
    suffix: str,
    *,
    debug: bool = False,
    stream: str = "stdout",
) -> list[str]:
    resolved = _resolve_type(type_, module)
    if _is_string(resolved, module):
        return [
            f'fputs(({expression}) == NULL ? "" : ({expression}), {stream});'
        ]
    if resolved.kind == "enum":
        return [f'fprintf({stream}, "%d", (int32_t)({expression}));']
    if resolved.kind in ("ptr", "func") or (
        resolved.kind == "named" and resolved.arguments
    ) or (resolved.kind == "named" and resolved.name == "null"):
        return [
            f'if ((uintptr_t)({expression}) == 0) {{',
            f'    fputs("null", {stream});',
            "} else {",
            f'    fprintf({stream}, "0x%" PRIxPTR, (uintptr_t)({expression}));',
            "}",
        ]
    if resolved.kind != "named":
        raise NativeLinkError(
            f"native runtime cannot print a value of type '{type_}'"
        )
    name = resolved.name
    if name == "bool":
        if debug:
            return [
                f'fputs(({expression}) ? "True" : "False", {stream});'
            ]
        return [
            f'fputs(({expression}) ? "true" : "false", {stream});'
        ]
    if name == "char":
        buffer = f"_platinum_char_{suffix}"
        return [
            f"char {buffer}[5];",
            f"platinum_encode_char((uint32_t)({expression}), {buffer});",
            f"fputs({buffer}, {stream});",
        ]
    if name in ("i8", "i16", "i32"):
        return [f'fprintf({stream}, "%d", (int)({expression}));']
    if name == "i64":
        return [f'fprintf({stream}, "%" PRId64, (int64_t)({expression}));']
    if name in ("u8", "u16", "u32"):
        return [f'fprintf({stream}, "%u", (unsigned)({expression}));']
    if name == "u64":
        return [f'fprintf({stream}, "%" PRIu64, (uint64_t)({expression}));']
    if name == "usize":
        return [f'fprintf({stream}, "%zu", (size_t)({expression}));']
    if name == "isize":
        return [f'fprintf({stream}, "%" PRIdPTR, (intptr_t)({expression}));']
    if name == "f32":
        return [f'fprintf({stream}, "%.9g", (double)({expression}));']
    if name == "f64":
        return [f'fprintf({stream}, "%.17g", (double)({expression}));']
    raise NativeLinkError(
        f"native runtime cannot print a value of type '{type_}'"
    )


def _emit_format_value(
    type_: IrType,
    expression: str,
    module: IrModule,
) -> list[str]:
    resolved = _resolve_type(type_, module)
    if _is_string(resolved, module):
        return [
            f"return platinum_format_string(arg0, {expression});"
        ]
    if resolved.kind == "enum":
        return [
            "char _platinum_rendered[128];",
            (
                'snprintf(_platinum_rendered, sizeof(_platinum_rendered), '
                f'"%d", (int32_t)({expression}));'
            ),
            "return platinum_format_string(arg0, _platinum_rendered);",
        ]
    if resolved.kind in ("ptr", "func") or (
        resolved.kind == "named" and resolved.arguments
    ) or (resolved.kind == "named" and resolved.name == "null"):
        return [
            "char _platinum_rendered[2 + sizeof(uintptr_t) * 2 + 1];",
            f"if ((uintptr_t)({expression}) == 0) {{",
            '    strcpy(_platinum_rendered, "null");',
            "} else {",
            (
                '    snprintf(_platinum_rendered, sizeof(_platinum_rendered), '
                f'"0x%" PRIxPTR, (uintptr_t)({expression}));'
            ),
            "}",
            "return platinum_format_string(arg0, _platinum_rendered);",
        ]
    if resolved.kind != "named":
        raise NativeLinkError(
            f"native runtime cannot format a value of type '{type_}'"
        )
    name = resolved.name
    if name == "bool":
        return [
            (
                f'return platinum_format_string(arg0, ({expression}) '
                '? "true" : "false");'
            )
        ]
    if name == "char":
        return [
            "char _platinum_rendered[5];",
            (
                "platinum_encode_char("
                f"(uint32_t)({expression}), _platinum_rendered);"
            ),
            "return platinum_format_string(arg0, _platinum_rendered);",
        ]
    if name in ("i8", "i16", "i32"):
        format_expression, argument = '"%d"', f"(int)({expression})"
    elif name == "i64":
        format_expression, argument = '"%" PRId64', f"(int64_t)({expression})"
    elif name in ("u8", "u16", "u32"):
        format_expression, argument = '"%u"', f"(unsigned)({expression})"
    elif name == "u64":
        format_expression, argument = '"%" PRIu64', f"(uint64_t)({expression})"
    elif name == "usize":
        format_expression, argument = '"%zu"', f"(size_t)({expression})"
    elif name == "isize":
        format_expression, argument = '"%" PRIdPTR', f"(intptr_t)({expression})"
    elif name == "f32":
        format_expression, argument = '"%.9g"', f"(double)({expression})"
    elif name == "f64":
        format_expression, argument = '"%.17g"', f"(double)({expression})"
    else:
        raise NativeLinkError(
            f"native runtime cannot format a value of type '{type_}'"
        )
    return [
        "char _platinum_rendered[128];",
        (
            "snprintf(_platinum_rendered, sizeof(_platinum_rendered), "
            f"{format_expression}, {argument});"
        ),
        "return platinum_format_string(arg0, _platinum_rendered);",
    ]


def _key_helpers(
    type_: IrType,
    module: IrModule,
    index: int,
) -> tuple[str, str, str]:
    resolved = _resolve_type(type_, module)
    if _is_string(resolved, module):
        return (
            "platinum_hash_string_key",
            "platinum_equal_string_key",
            "",
        )
    c_type = _c_type(resolved, module)
    hash_name = f"platinum_hash_key_{index}"
    equal_name = f"platinum_equal_key_{index}"
    if resolved.kind == "named" and resolved.name in ("f32", "f64"):
        float_type = c_type
        zero = "0.0f" if resolved.name == "f32" else "0.0"
        helper_source = f"""
static uint64_t {hash_name}(const void *raw_key) {{
    {float_type} value;
    memcpy(&value, raw_key, sizeof(value));
    if (value == {zero}) {{
        return UINT64_C(0);
    }}
    return platinum_hash_bytes((const unsigned char *)&value, sizeof(value));
}}

static int {equal_name}(const void *left, const void *right) {{
    {float_type} left_value;
    {float_type} right_value;
    memcpy(&left_value, left, sizeof(left_value));
    memcpy(&right_value, right, sizeof(right_value));
    return left_value == right_value;
}}
"""
    else:
        helper_source = f"""
static uint64_t {hash_name}(const void *raw_key) {{
    return platinum_hash_bytes(
        (const unsigned char *)raw_key,
        sizeof({c_type})
    );
}}

static int {equal_name}(const void *left, const void *right) {{
    return memcmp(left, right, sizeof({c_type})) == 0;
}}
"""
    return hash_name, equal_name, helper_source


def _native_collection_wrapper(
    function: IrFunction,
    kind: str,
    module: IrModule,
    wrapper_name: str,
    map_key_helpers: tuple[str, str] | None,
) -> str:
    parameter_types = tuple(parameter.type for parameter in function.params)
    if not parameter_types:
        raise NativeLinkError(
            f"invalid standard-library signature for '{function.name}'"
        )

    if kind.startswith("list_"):
        list_type = parameter_types[0]
        element_type = _collection_arguments(
            list_type,
            "List",
            1,
            module,
            function.name,
        )[0]
        if kind == "list_push":
            valid = (
                len(parameter_types) == 2
                and _same_type(parameter_types[1], element_type, module)
                and _same_type(function.return_type, list_type, module)
            )
            body = [
                (
                    "return platinum_list_push("
                    f"arg0, &arg1, sizeof(arg1));"
                )
            ]
        elif kind == "list_len":
            valid = (
                len(parameter_types) == 1
                and _is_named_type(function.return_type, "usize", module)
            )
            body = ["return platinum_list_len(arg0);"]
        elif kind == "list_get":
            valid = (
                len(parameter_types) == 2
                and _is_named_type(parameter_types[1], "usize", module)
                and _same_type(function.return_type, element_type, module)
            )
            body = [
                f"{_c_type(element_type, module)} result;",
                (
                    "platinum_list_get("
                    "arg0, (size_t)arg1, &result, sizeof(result));"
                ),
                "return result;",
            ]
        elif kind == "list_set":
            valid = (
                len(parameter_types) == 3
                and _is_named_type(parameter_types[1], "usize", module)
                and _same_type(parameter_types[2], element_type, module)
                and _is_void(function.return_type, module)
            )
            body = [
                (
                    "platinum_list_set("
                    "arg0, (size_t)arg1, &arg2, sizeof(arg2));"
                )
            ]
        elif kind == "list_pop":
            valid = (
                len(parameter_types) == 1
                and _same_type(function.return_type, element_type, module)
            )
            body = [
                f"{_c_type(element_type, module)} result;",
                "platinum_list_pop(arg0, &result, sizeof(result));",
                "return result;",
            ]
        else:
            raise NativeLinkError(
                f"no native runtime implementation for '{function.name}'"
            )
        if not valid:
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return_type = _c_type(function.return_type, module)
        parameter_c_types = tuple(
            _c_type(parameter.type, module)
            for parameter in function.params
        )
        return _render_wrapper(
            function.name,
            wrapper_name,
            return_type,
            parameter_c_types,
            tuple(f"arg{index}" for index in range(len(parameter_types))),
            body,
        )

    map_type = parameter_types[0]
    key_type, value_type = _collection_arguments(
        map_type,
        "Map",
        2,
        module,
        function.name,
    )
    if map_key_helpers is None:
        raise NativeLinkError(
            f"missing native Map key helpers for '{function.name}'"
        )
    hash_name, equal_name = map_key_helpers
    if kind == "map_put":
        valid = (
            len(parameter_types) == 3
            and _same_type(parameter_types[1], key_type, module)
            and _same_type(parameter_types[2], value_type, module)
            and _same_type(function.return_type, map_type, module)
        )
        body = [
            (
                "return platinum_map_put("
                f"arg0, &arg1, sizeof(arg1), &arg2, sizeof(arg2), "
                f"{hash_name}, {equal_name});"
            )
        ]
    elif kind == "map_len":
        valid = (
            len(parameter_types) == 1
            and _is_named_type(function.return_type, "usize", module)
        )
        body = ["return platinum_map_len(arg0);"]
    elif kind in ("map_contains", "map_remove"):
        valid = (
            len(parameter_types) == 2
            and _same_type(parameter_types[1], key_type, module)
            and _is_named_type(function.return_type, "bool", module)
        )
        map_operation = (
            "platinum_map_contains"
            if kind == "map_contains"
            else "platinum_map_remove"
        )
        body = [
            (
                f"return {map_operation}("
                f"arg0, &arg1, sizeof(arg1), {hash_name}, {equal_name});"
            )
        ]
    elif kind == "map_get":
        valid = (
            len(parameter_types) == 2
            and _same_type(parameter_types[1], key_type, module)
            and _same_type(function.return_type, value_type, module)
        )
        body = [
            f"{_c_type(value_type, module)} result;",
            (
                "platinum_map_get("
                f"arg0, &arg1, sizeof(arg1), &result, sizeof(result), "
                f"{hash_name}, {equal_name});"
            ),
            "return result;",
        ]
    else:
        raise NativeLinkError(
            f"no native runtime implementation for '{function.name}'"
        )
    if not valid:
        raise NativeLinkError(
            f"invalid standard-library signature for '{function.name}'"
        )
    return_type = _c_type(function.return_type, module)
    parameter_c_types = tuple(
        _c_type(parameter.type, module)
        for parameter in function.params
    )
    return _render_wrapper(
        function.name,
        wrapper_name,
        return_type,
        parameter_c_types,
        tuple(f"arg{index}" for index in range(len(parameter_types))),
        body,
    )


def _render_wrapper(
    symbol: str,
    wrapper_name: str,
    return_type: str,
    parameter_types: tuple[str, ...],
    argument_names: tuple[str, ...],
    body: list[str],
) -> str:
    parameters = ", ".join(
        f"{type_} {name}"
        for type_, name in zip(parameter_types, argument_names)
    ) or "void"
    signature = (
        f"{return_type} {wrapper_name}({parameters}) "
        f"__asm__({json.dumps(symbol)});"
    )
    definition = f"{return_type} {wrapper_name}({parameters}) {{"
    lines = [signature, definition]
    lines.extend(f"    {statement}" for statement in body)
    lines.append("}")
    return "\n".join(lines)


def _native_function_wrapper(
    function: IrFunction,
    kind: str,
    module: IrModule,
    wrapper_name: str,
) -> str:
    parameter_types = tuple(parameter.type for parameter in function.params)
    if kind in (
        "path_join",
        "path_parent",
        "path_parent_cstr",
        "path_filename",
        "path_module_file",
        "path_exists",
    ):
        expected_parameters = 2 if kind == "path_join" else 1
        valid = (
            len(parameter_types) == expected_parameters
            and all(
                (
                    _is_byte_pointer(type_, module)
                    if kind == "path_parent_cstr"
                    else _is_string(type_, module)
                )
                for type_ in parameter_types
            )
            and (
                _is_named_type(function.return_type, "bool", module)
                if kind == "path_exists"
                else _is_string(function.return_type, module)
            )
        )
        if not valid:
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        c_function = {
            "path_join": "platinum_path_join",
            "path_parent": "platinum_path_parent",
            "path_parent_cstr": "platinum_path_parent",
            "path_filename": "platinum_path_filename",
            "path_module_file": "platinum_path_module_file",
            "path_exists": "platinum_path_exists",
        }[kind]
        c_arguments = ", ".join(f"(const char *)arg{index}" for index in range(expected_parameters))
        if kind == "path_exists":
            body = [f"return (_Bool){c_function}({c_arguments});"]
        else:
            body = [f"return {c_function}({c_arguments});"]
        return _render_wrapper(
            function.name,
            wrapper_name,
            _c_type(function.return_type, module),
            tuple(_c_type(type_, module) for type_ in parameter_types),
            tuple(f"arg{index}" for index in range(len(parameter_types))),
            body,
        )

    if kind in ("print", "println", "eprint", "eprintln"):
        if len(parameter_types) != 1 or not _is_void(
            function.return_type,
            module,
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        stream = "stderr" if kind in ("eprint", "eprintln") else "stdout"
        body = _emit_print_value(
            parameter_types[0],
            "arg0",
            module,
            wrapper_name,
            stream=stream,
        )
        if kind in ("println", "eprintln"):
            body.append(f"fputc('\\n', {stream});")
        body.append(f"fflush({stream});")
        return _render_wrapper(
            function.name,
            wrapper_name,
            "void",
            (_c_type(parameter_types[0], module),),
            ("arg0",),
            body,
        )

    if kind == "format":
        if (
            len(parameter_types) != 2
            or not _is_string(parameter_types[0], module)
            or not _is_string(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        body = _emit_format_value(parameter_types[1], "arg1", module)
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            tuple(_c_type(type_, module) for type_ in parameter_types),
            ("arg0", "arg1"),
            body,
        )

    if kind == "byte_length":
        if (
            len(parameter_types) != 1
            or not _is_string(parameter_types[0], module)
            or not _is_named_type(function.return_type, "usize", module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "size_t",
            ("char *",),
            ("arg0",),
            ["return platinum_string_byte_length(arg0);"],
        )

    if kind == "string_slice":
        if (
            len(parameter_types) != 3
            or not _is_string(parameter_types[0], module)
            or not _is_named_type(parameter_types[1], "usize", module)
            or not _is_named_type(parameter_types[2], "usize", module)
            or not _is_string(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            tuple(_c_type(type_, module) for type_ in parameter_types),
            ("arg0", "arg1", "arg2"),
            [
                (
                    "return platinum_string_slice("
                    "arg0, (size_t)arg1, (size_t)arg2);"
                )
            ],
        )

    if kind == "string_concat":
        if (
            len(parameter_types) != 2
            or not _is_string(parameter_types[0], module)
            or not _is_string(parameter_types[1], module)
            or not _is_string(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            ("char *", "char *"),
            ("arg0", "arg1"),
            ["return platinum_string_concat(arg0, arg1);"],
        )

    if kind == "read_line":
        if parameter_types or not _is_string(function.return_type, module):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            (),
            (),
            ["return platinum_read_line();"],
        )

    if kind == "read_file":
        if (
            len(parameter_types) != 1
            or not _is_byte_pointer(parameter_types[0], module)
            or not _is_string(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            (_c_type(parameter_types[0], module),),
            ("arg0",),
            ["return platinum_read_file((const char *)arg0);"],
        )

    if kind == "read_file_path":
        if (
            len(parameter_types) != 1
            or not _is_string(parameter_types[0], module)
            or not _is_string(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "char *",
            ("char *",),
            ("arg0",),
            ["return platinum_read_file((const char *)arg0);"],
        )

    if kind == "write_file":
        if (
            len(parameter_types) != 2
            or not _is_byte_pointer(parameter_types[0], module)
            or not _is_string(parameter_types[1], module)
            or not _is_void(function.return_type, module)
        ):
            raise NativeLinkError(
                f"invalid standard-library signature for '{function.name}'"
            )
        return _render_wrapper(
            function.name,
            wrapper_name,
            "void",
            tuple(_c_type(type_, module) for type_ in parameter_types),
            ("arg0", "arg1"),
            ["platinum_write_file((const char *)arg0, arg1);"],
        )

    raise NativeLinkError(
        f"no native runtime implementation for '{function.name}'"
    )


def _debug_wrapper(
    symbol: str,
    argument_types: tuple[IrType, ...],
    module: IrModule,
    wrapper_name: str,
) -> str:
    body: list[str] = []
    for index, type_ in enumerate(argument_types):
        if index:
            body.append("fputc(' ', stdout);")
        body.extend(
            _emit_print_value(
                type_,
                f"arg{index}",
                module,
                str(index),
                debug=True,
            )
        )
    body.extend(("fputc('\\n', stdout);", "fflush(stdout);"))
    return _render_wrapper(
        symbol,
        wrapper_name,
        "void",
        tuple(_c_type(type_, module) for type_ in argument_types),
        tuple(f"arg{index}" for index in range(len(argument_types))),
        body,
    )


def _native_runtime_source(
    module: IrModule,
    *,
    allow_external_libraries: bool = False,
) -> str:
    debug_signatures: dict[str, tuple[IrType, ...]] = {}
    for function in module.functions.values():
        for block in function.blocks:
            for instruction in block.instructions:
                if instruction.op != "debug_print":
                    continue
                if instruction.result is not None or not all(
                    isinstance(operand, IrValue)
                    for operand in instruction.operands
                ):
                    raise NativeLinkError(
                        "debug_print requires typed arguments and cannot have a result"
                    )
                argument_types = tuple(
                    operand.type
                    for operand in instruction.operands
                    if isinstance(operand, IrValue)
                )
                debug_signatures[debug_print_symbol(argument_types)] = (
                    argument_types
                )

    missing: list[str] = []
    functions: list[tuple[str, IrFunction, str]] = []
    for name in sorted(referenced_external_functions(module)):
        if name in debug_signatures:
            continue
        function = module.functions.get(name)
        if function is None:
            missing.append(name)
            continue
        if function.blocks:
            continue
        kind = runtime_function_kind(name)
        if kind is None:
            if allow_external_libraries or function.link_library is not None:
                continue
            missing.append(name)
            continue
        functions.append((name, function, kind))
    if missing:
        names = ", ".join(missing)
        raise NativeLinkError(
            "no native runtime implementation for external function(s): "
            f"{names}"
        )

    wrappers: list[str] = []
    key_helpers: list[str] = []
    helper_keys: dict[IrType, tuple[str, str]] = {}
    wrapper_index = 0
    for symbol in sorted(debug_signatures):
        wrapper_name = f"platinum_native_wrapper_{wrapper_index}"
        wrappers.append(
            _debug_wrapper(
                symbol,
                debug_signatures[symbol],
                module,
                wrapper_name,
            )
        )
        wrapper_index += 1

    for symbol, function, kind in functions:
        wrapper_name = f"platinum_native_wrapper_{wrapper_index}"
        map_key_helpers: tuple[str, str] | None = None
        if kind.startswith(("list_", "map_")):
            if kind.startswith("map_") and function.params:
                type_arguments = _collection_arguments(
                    function.params[0].type,
                    "Map",
                    2,
                    module,
                    function.name,
                )
                key_type = type_arguments[0]
                resolved_key_type = _resolve_type(key_type, module)
                if resolved_key_type not in helper_keys:
                    hash_name, equal_name, helper_source = _key_helpers(
                        resolved_key_type,
                        module,
                        len(helper_keys),
                    )
                    helper_keys[resolved_key_type] = (hash_name, equal_name)
                    if helper_source:
                        key_helpers.append(helper_source)
                map_key_helpers = helper_keys[resolved_key_type]
            generated_wrapper = _native_collection_wrapper(
                function,
                kind,
                module,
                wrapper_name,
                map_key_helpers,
            )
            wrappers.append(generated_wrapper)
        else:
            wrappers.append(
                _native_function_wrapper(
                    function,
                    kind,
                    module,
                    wrapper_name,
                )
            )
        wrapper_index += 1

    if not wrappers:
        return ""
    return "\n".join((_C_RUNTIME, *key_helpers, *wrappers))


def _validate_main(module: IrModule) -> None:
    entry = module.functions.get("main")
    if entry is None or not entry.blocks:
        raise NativeLinkError(
            "a native executable requires a defined 'main' function"
        )
    if entry.params:
        if (
            len(entry.params) != 2
            or not _is_named_type(entry.params[0].type, "i32", module)
            or not _is_argv_type(entry.params[1].type, module)
        ):
            raise NativeLinkError(
                "native executable entry point 'main' must take no arguments "
                "or `(i32, **u8)`"
            )
    if not _is_named_type(entry.return_type, "i32", module):
        raise NativeLinkError(
            "native executable entry point 'main' must return i32"
        )


def _collect_native_libraries(
    module: IrModule,
    libraries: Sequence[str | Path],
    static_libraries: Sequence[str | Path],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    shared = list(dict.fromkeys(str(name) for name in libraries))
    static = list(dict.fromkeys(str(name) for name in static_libraries))
    static_keys = {os.path.normcase(name): name for name in static}
    for name in shared:
        if os.path.normcase(name) in static_keys:
            raise NativeLinkError(
                f"library '{name}' is configured as both shared and static"
            )

    def add_library(name: str, kind: str) -> None:
        key = os.path.normcase(name)
        destination = shared if kind == "shared" else static
        other = static if kind == "shared" else shared
        if any(os.path.normcase(existing) == key for existing in other):
            raise NativeLinkError(
                f"library '{name}' is configured as both shared and static"
            )
        if not any(os.path.normcase(existing) == key for existing in destination):
            destination.append(name)

    for _, function in referenced_foreign_functions(module):
        try:
            validate_c_abi_function(function, module)
        except ForeignFunctionError as error:
            raise NativeLinkError(str(error)) from error
        if function.link_library is None:
            continue
        if function.link_kind not in ("shared", "static"):
            raise NativeLinkError(
                f"external function '{function.name}' has invalid library metadata"
            )
        add_library(function.link_library, function.link_kind)

    return tuple(shared), tuple(static)


def _native_library_arguments(name: str, kind: str) -> list[str]:
    path = Path(name).expanduser()
    has_directory = path.is_absolute() or os.sep in name or (
        os.altsep is not None and os.altsep in name
    )
    lower_name = name.lower()

    if os.name == "nt":
        if has_directory:
            resolved_path = path.resolve()
            if kind == "shared" and lower_name.endswith(".dll"):
                import_library = resolved_path.with_suffix(".lib")
                if not import_library.is_file():
                    raise NativeLinkError(
                        f"shared library '{name}' needs a Windows import library; "
                        f"expected '{import_library}'"
                    )
                return [str(import_library)]
            if not resolved_path.is_file():
                raise NativeLinkError(
                    f"library file '{resolved_path}' does not exist"
                )
            return [str(resolved_path)]
        if kind == "static" and lower_name.endswith(".dll"):
            raise NativeLinkError(
                f"static library '{name}' must be an archive, not a DLL"
            )
        if kind == "shared" and lower_name.endswith(".dll"):
            name = name[:-4]
        if lower_name.endswith((".lib", ".a")):
            name = name.rsplit(".", 1)[0]
        return [f"-l{name}"]

    if has_directory:
        resolved_path = path.resolve()
        if not resolved_path.is_file():
            raise NativeLinkError(
                f"library file '{resolved_path}' does not exist"
            )
        if kind == "static" and (
            ".so" in lower_name or lower_name.endswith(".dylib")
        ):
            raise NativeLinkError(
                f"static library '{name}' must be an archive, not a shared library"
            )
        if kind == "shared" and lower_name.endswith(".a"):
            raise NativeLinkError(
                f"shared library '{name}' is a static archive; use --link-static"
            )
        return [str(resolved_path)]

    if kind == "static":
        if lower_name.endswith((".so", ".dylib")):
            raise NativeLinkError(
                f"static library '{name}' must be an archive, not a shared library"
            )
        library_arg = (
            f"-l:{name}"
            if lower_name.endswith(".a")
            else f"-l{name.removeprefix('lib')}"
        )
        return ["-Wl,-Bstatic", library_arg, "-Wl,-Bdynamic"]

    if lower_name.endswith(".a"):
        raise NativeLinkError(
            f"shared library '{name}' is a static archive; use --link-static"
        )
    if ".so" in lower_name or lower_name.endswith(".dylib"):
        return [f"-l:{name}"]
    return [f"-l{name.removeprefix('lib')}"]


def link_executable(
    module: IrModule,
    output: str | Path,
    *,
    libraries: Sequence[str | Path] = (),
    static_libraries: Sequence[str | Path] = (),
    library_paths: Sequence[str | Path] = (),
) -> Path:
    """Link an IR module, its native runtime, and user C ABI libraries."""

    _validate_main(module)
    linker = shutil.which("clang")
    if linker is None:
        raise NativeLinkError(
            "clang was not found on PATH; install LLVM clang to link executables"
        )

    try:
        resolved_library_paths = validate_library_search_paths(library_paths)
    except ForeignFunctionError as error:
        raise NativeLinkError(str(error)) from error
    shared_libraries, native_static_libraries = _collect_native_libraries(
        module,
        libraries,
        static_libraries,
    )

    output_path = Path(output).resolve()
    if output_path.exists() and output_path.is_dir():
        raise NativeLinkError(f"output path '{output_path}' is a directory")
    if not output_path.parent.is_dir():
        raise NativeLinkError(
            f"output directory '{output_path.parent}' does not exist"
        )

    object_code = emit_object(module)
    runtime_source = _native_runtime_source(
        module,
        allow_external_libraries=bool(
            shared_libraries or native_static_libraries
        ),
    )
    try:
        with tempfile.TemporaryDirectory(
            prefix=".platinum-",
            dir=output_path.parent,
        ) as directory:
            temporary_directory = Path(directory)
            object_path = temporary_directory / "module.obj"
            executable_path = temporary_directory / "program.exe"
            object_path.write_bytes(object_code)
            command = [linker, str(object_path)]
            if runtime_source:
                runtime_path = temporary_directory / "runtime.c"
                runtime_path.write_text(runtime_source, encoding="utf-8")
                command.append(str(runtime_path))
            for path in resolved_library_paths:
                command.extend(("-L", str(path)))
            if os.name != "nt":
                command.extend(
                    f"-Wl,-rpath,{path}" for path in resolved_library_paths
                )
            for name in native_static_libraries:
                command.extend(_native_library_arguments(name, "static"))
            for name in shared_libraries:
                command.extend(_native_library_arguments(name, "shared"))
            command.extend(("-o", str(executable_path)))
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if result.returncode != 0:
                diagnostic = (result.stderr or result.stdout).strip()
                raise NativeLinkError(
                    f"native link failed with exit code {result.returncode}: "
                    f"{diagnostic}"
                )
            if not executable_path.is_file():
                raise NativeLinkError(
                    "clang reported success but did not produce an executable"
                )
            os.replace(executable_path, output_path)
    except NativeLinkError:
        raise
    except OSError as error:
        raise NativeLinkError(
            f"could not create native executable '{output_path}': {error}"
        ) from error
    return output_path
