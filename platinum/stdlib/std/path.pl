priv func __runtime_join(left: std::string, right: std::string) -> std::string;
priv func __runtime_parent(path: std::string) -> std::string;
priv func __runtime_parent_cstr(path: *u8) -> std::string;
priv func __runtime_filename(path: std::string) -> std::string;
priv func __runtime_module_file(module: std::string) -> std::string;
priv func __runtime_exists(path: std::string) -> bool;

# Joins two filesystem paths using the current platform's separator.
pub func join(left: std::string, right: std::string) -> std::string {
    return __runtime_join(left, right);
}

# Returns the parent directory, or "." when path has no parent.
pub func parent(path: std::string) -> std::string {
    return __runtime_parent(path);
}

# Returns the parent directory of a NUL-terminated path, or "." if absent.
pub func parent_cstr(path: *u8) -> std::string {
    return __runtime_parent_cstr(path);
}

# Returns the final path component.
pub func filename(path: std::string) -> std::string {
    return __runtime_filename(path);
}

# Converts a module name such as "std::io" to "std/io.pl".
pub func module_file(module: std::string) -> std::string {
    return __runtime_module_file(module);
}

# Reports whether path names an existing file or directory.
pub func exists(path: std::string) -> bool {
    return __runtime_exists(path);
}
