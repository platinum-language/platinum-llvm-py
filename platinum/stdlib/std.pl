import std::io as io;

# Public spelling for the built-in UTF-8 string value type.
pub type string = std::string;

# Writes one value without appending a newline.
pub func print<T>(value: T) {
    io::print(value);
}
