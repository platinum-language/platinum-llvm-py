# Host runtime primitives. Public functions below are implemented in Platinum.
priv func __runtime_print<T>(value: T);
priv func __runtime_println<T>(value: T);
priv func __runtime_eprint<T>(value: T);
priv func __runtime_eprintln<T>(value: T);
priv func __runtime_format<T>(template: std::string, value: T) -> std::string;
priv func __runtime_read_line() -> std::string;
priv func __runtime_read_file(path: *u8) -> std::string;
priv func __runtime_read_file_path(path: std::string) -> std::string;
priv func __runtime_write_file(path: *u8, contents: std::string);
priv func __runtime_byte_length(value: std::string) -> usize;
priv func __runtime_slice(
    value: std::string,
    start: usize,
    length: usize,
) -> std::string;
priv func __runtime_concat(
    left: std::string,
    right: std::string,
) -> std::string;

# Writes one value without appending a newline.
pub func print<T>(value: T) {
    __runtime_print(value);
}

# Prints one value followed by a newline.
pub func println<T>(value: T) {
    __runtime_println(value);
}

# Writes one value to stderr without appending a newline.
pub func eprint<T>(value: T) {
    __runtime_eprint(value);
}

# Writes one value to stderr followed by a newline.
pub func eprintln<T>(value: T) {
    __runtime_eprintln(value);
}

# Replaces the first "{}" in template, or appends value when none is present.
pub func format<T>(template: std::string, value: T) -> std::string {
    return __runtime_format(template, value);
}

# Reads one line and removes its trailing line ending.
pub func read_line() -> std::string {
    return __runtime_read_line();
}

# Reads a NUL-terminated path; file contents with embedded NUL bytes are rejected.
pub func read_file(path: *u8) -> std::string {
    return __runtime_read_file(path);
}

# Reads a file using a path already represented as a Platinum string.
pub func read_file_path(path: std::string) -> std::string {
    return __runtime_read_file_path(path);
}

# Replaces the destination file with the supplied NUL-terminated string.
pub func write_file(path: *u8, contents: std::string) {
    __runtime_write_file(path, contents);
}

# Returns the number of bytes before the string's NUL terminator.
pub func byte_length(value: std::string) -> usize {
    return __runtime_byte_length(value);
}

# Copies a byte range from a string; start and length are byte offsets.
pub func slice(
    value: std::string,
    start: usize,
    length: usize,
) -> std::string {
    return __runtime_slice(value, start, length);
}

# Concatenates two strings into a newly allocated string.
pub func concat(left: std::string, right: std::string) -> std::string {
    return __runtime_concat(left, right);
}
