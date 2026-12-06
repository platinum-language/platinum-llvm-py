import std::io as io;
from std::collections import List;

priv func is_digit(byte: u8) -> bool {
    return byte >= 48u8 && byte <= 57u8;
}

priv func is_identifier_start(byte: u8) -> bool {
    return (byte >= 65u8 && byte <= 90u8)
        || (byte >= 97u8 && byte <= 122u8)
        || byte == 95u8
        || byte >= 128u8;
}

priv func is_identifier_continue(byte: u8) -> bool {
    return is_identifier_start(byte) || is_digit(byte);
}

priv func is_space(byte: u8) -> bool {
    return byte == 32u8 || byte == 9u8 || byte == 10u8 || byte == 13u8;
}

priv func is_character_literal(
    source: std::string,
    index: usize,
    length: usize,
) -> bool {
    if index + 1 >= length {
        return false;
    }

    let first: u8 = source[index + 1];
    if first == 92u8 {
        if index + 2 >= length {
            return false;
        }
        let escape: u8 = source[index + 2];
        mut cursor: usize = index + 3;
        if escape == 120u8 {
            cursor += 2;
        } else if escape == 117u8 && cursor < length && source[cursor] == 123u8 {
            cursor += 1;
            while cursor < length && source[cursor] != 125u8 {
                cursor += 1;
            }
            if cursor < length {
                cursor += 1;
            }
        }
        return cursor < length && source[cursor] == 39u8;
    }

    if first < 128u8 {
        return index + 2 < length && source[index + 2] == 39u8;
    }

    mut cursor: usize = index + 2;
    while cursor < length && source[cursor] >= 128u8 && source[cursor] <= 191u8 {
        cursor += 1;
    }
    return cursor < length && source[cursor] == 39u8;
}

priv func number_end(
    source: std::string,
    start: usize,
    length: usize,
) -> usize {
    mut cursor: usize = start;
    if cursor + 1 < length
        && source[cursor] == 48u8
        && (source[cursor + 1] == 120u8
            || source[cursor + 1] == 88u8
            || source[cursor + 1] == 98u8
            || source[cursor + 1] == 66u8
            || source[cursor + 1] == 111u8
            || source[cursor + 1] == 79u8)
    {
        cursor += 2;
        while cursor < length && is_identifier_continue(source[cursor]) {
            cursor += 1;
        }
        return cursor;
    }

    while cursor < length
        && (is_digit(source[cursor]) || source[cursor] == 95u8)
    {
        cursor += 1;
    }
    if cursor + 1 < length
        && source[cursor] == 46u8
        && is_digit(source[cursor + 1])
    {
        cursor += 1;
        while cursor < length
            && (is_digit(source[cursor]) || source[cursor] == 95u8)
        {
            cursor += 1;
        }
    }
    if cursor < length
        && (source[cursor] == 101u8 || source[cursor] == 69u8)
    {
        cursor += 1;
        if cursor < length
            && (source[cursor] == 43u8 || source[cursor] == 45u8)
        {
            cursor += 1;
        }
        while cursor < length
            && (is_digit(source[cursor]) || source[cursor] == 95u8)
        {
            cursor += 1;
        }
    }
    while cursor < length && is_identifier_continue(source[cursor]) {
        cursor += 1;
    }
    return cursor;
}

priv func operator_width(
    source: std::string,
    index: usize,
    length: usize,
) -> usize {
    if index + 3 < length
        && source[index] == 62u8
        && source[index + 1] == 62u8
        && source[index + 2] == 62u8
        && source[index + 3] == 61u8
    {
        return 4;
    }
    if index + 2 < length
        && ((source[index] == 60u8
                && source[index + 1] == 60u8
                && source[index + 2] == 61u8)
            || (source[index] == 62u8
                && source[index + 1] == 62u8
                && source[index + 2] == 61u8))
    {
        return 3;
    }
    if index + 2 < length
        && source[index] == 62u8
        && source[index + 1] == 62u8
        && source[index + 2] == 62u8
    {
        return 3;
    }

    if index + 1 >= length {
        return 1;
    }

    let first: u8 = source[index];
    let second: u8 = source[index + 1];
    if (first == 61u8 && second == 61u8)
        || (first == 33u8 && second == 61u8)
        || (first == 60u8 && (second == 61u8 || second == 60u8))
        || (first == 62u8 && (second == 61u8 || second == 62u8))
        || (first == 38u8 && (second == 38u8 || second == 61u8))
        || (first == 124u8 && (second == 124u8 || second == 61u8))
        || (first == 94u8 && second == 61u8)
        || (first == 43u8 && second == 61u8)
        || (first == 45u8 && (second == 61u8 || second == 62u8))
        || (first == 42u8 && second == 61u8)
        || (first == 47u8 && second == 61u8)
        || (first == 37u8 && second == 61u8)
        || (first == 58u8 && second == 58u8)
    {
        return 2;
    }
    return 1;
}

pub func tokenize(source: std::string) -> List<std::string> {
    mut tokens: List<std::string> = null;
    mut index: usize = 0;
    let length: usize = io::byte_length(source);

    while index < length {
        let byte: u8 = source[index];
        if is_space(byte) {
            index += 1;
        } else if byte == 35u8 {
            if index + 1 < length && source[index + 1] == 42u8 {
                index += 2;
                while index + 1 < length
                    && !(source[index] == 42u8 && source[index + 1] == 35u8)
                {
                    index += 1;
                }
                if index + 1 < length {
                    index += 2;
                }
            } else {
                while index < length && source[index] != 10u8 {
                    index += 1;
                }
            }
        } else if is_identifier_start(byte) {
            let start: usize = index;
            index += 1;
            while index < length && is_identifier_continue(source[index]) {
                index += 1;
            }
            tokens = tokens.push(io::slice(source, start, index - start));
        } else if is_digit(byte) {
            let start: usize = index;
            index = number_end(source, start, length);
            tokens = tokens.push(io::slice(source, start, index - start));
        } else if byte == 39u8 && !is_character_literal(source, index, length) {
            tokens = tokens.push(io::slice(source, index, 1));
            index += 1;
        } else if byte == 34u8 || byte == 39u8 {
            let start: usize = index;
            let quote: u8 = byte;
            index += 1;
            while index < length && source[index] != quote {
                if source[index] == 92u8 && index + 1 < length {
                    index += 1;
                }
                index += 1;
            }
            if index < length {
                index += 1;
            }
            tokens = tokens.push(io::slice(source, start, index - start));
        } else {
            let width: usize = operator_width(source, index, length);
            tokens = tokens.push(io::slice(source, index, width));
            index += width;
        }
    }

    return tokens;
}
