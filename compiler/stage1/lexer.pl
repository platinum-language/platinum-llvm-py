import std::io as io;
from std::collections import List;

priv func is_digit(byte: u8) -> bool {
    return byte >= b'0' && byte <= b'9';
}

priv func is_identifier_start(byte: u8) -> bool {
    return (byte >= b'A' && byte <= b'Z')
        || (byte >= b'a' && byte <= b'z')
        || byte == b'_'
        || byte >= b'\x80';
}

priv func is_identifier_continue(byte: u8) -> bool {
    return is_identifier_start(byte) || is_digit(byte);
}

priv func is_space(byte: u8) -> bool {
    return byte == b' '
        || byte == b'\t'
        || byte == b'\n'
        || byte == b'\r'
        || byte == b'\x0B'
        || byte == b'\x0C';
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
    if first == b'\\' {
        if index + 2 >= length {
            return false;
        }
        let escape: u8 = source[index + 2];
        mut cursor: usize = index + 3;
        if escape == b'x' {
            cursor += 2;
        } else if escape == b'u' && cursor < length && source[cursor] == b'{' {
            cursor += 1;
            while cursor < length && source[cursor] != b'}' {
                cursor += 1;
            }
            if cursor < length {
                cursor += 1;
            }
        }
        return cursor < length && source[cursor] == b'\'';
    }

    if first < b'\x80' {
        return index + 2 < length && source[index + 2] == b'\'';
    }

    mut cursor: usize = index + 2;
    while cursor < length && source[cursor] >= b'\x80' && source[cursor] <= b'\xBF' {
        cursor += 1;
    }
    return cursor < length && source[cursor] == b'\'';
}

priv func number_end(
    source: std::string,
    start: usize,
    length: usize,
) -> usize {
    mut cursor: usize = start;
    if cursor + 1 < length
        && source[cursor] == b'0'
        && (source[cursor + 1] == b'x'
            || source[cursor + 1] == b'X'
            || source[cursor + 1] == b'b'
            || source[cursor + 1] == b'B'
            || source[cursor + 1] == b'o'
            || source[cursor + 1] == b'O')
    {
        cursor += 2;
        while cursor < length && is_identifier_continue(source[cursor]) {
            cursor += 1;
        }
        return cursor;
    }

    while cursor < length
        && (is_digit(source[cursor]) || source[cursor] == b'_')
    {
        cursor += 1;
    }
    if cursor < length && source[cursor] == b'.' {
        cursor += 1;
        while cursor < length
            && (is_digit(source[cursor]) || source[cursor] == b'_')
        {
            cursor += 1;
        }
    }
    if cursor < length
        && (source[cursor] == b'e' || source[cursor] == b'E')
    {
        cursor += 1;
        if cursor < length
            && (source[cursor] == b'+' || source[cursor] == b'-')
        {
            cursor += 1;
        }
        while cursor < length
            && (is_digit(source[cursor]) || source[cursor] == b'_')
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
        && source[index] == b'>'
        && source[index + 1] == b'>'
        && source[index + 2] == b'>'
        && source[index + 3] == b'='
    {
        return 4;
    }
    if index + 2 < length
        && ((source[index] == b'<'
                && source[index + 1] == b'<'
                && source[index + 2] == b'=')
            || (source[index] == b'>'
                && source[index + 1] == b'>'
                && source[index + 2] == b'='))
    {
        return 3;
    }
    if index + 2 < length
        && source[index] == b'>'
        && source[index + 1] == b'>'
        && source[index + 2] == b'>'
    {
        return 3;
    }

    if index + 1 >= length {
        return 1;
    }

    let first: u8 = source[index];
    let second: u8 = source[index + 1];
    if (first == b'=' && second == b'=')
        || (first == b'!' && second == b'=')
        || (first == b'<' && (second == b'=' || second == b'<'))
        || (first == b'>' && (second == b'=' || second == b'>'))
        || (first == b'&' && (second == b'&' || second == b'='))
        || (first == b'|' && (second == b'|' || second == b'='))
        || (first == b'^' && second == b'=')
        || (first == b'+' && second == b'=')
        || (first == b'-' && (second == b'=' || second == b'>'))
        || (first == b'*' && second == b'=')
        || (first == b'/' && second == b'=')
        || (first == b'%' && second == b'=')
        || (first == b':' && second == b':')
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
        } else if byte == b'#' {
            if index + 1 < length && source[index + 1] == b'*' {
                index += 2;
                while index + 1 < length
                    && !(source[index] == b'*' && source[index + 1] == b'#')
                {
                    index += 1;
                }
                if index + 1 < length {
                    index += 2;
                }
            } else {
                while index < length && source[index] != b'\n' {
                    index += 1;
                }
            }
        } else if byte == b'b'
            && index + 1 < length
            && source[index + 1] == b'\''
        {
            let start: usize = index;
            index += 2;
            while index < length && source[index] != b'\'' {
                if source[index] == b'\\' && index + 1 < length {
                    index += 1;
                }
                index += 1;
            }
            if index < length {
                index += 1;
            }
            tokens = tokens.push(io::slice(source, start, index - start));
        } else if is_identifier_start(byte) {
            let start: usize = index;
            index += 1;
            while index < length && is_identifier_continue(source[index]) {
                index += 1;
            }
            tokens = tokens.push(io::slice(source, start, index - start));
        } else if is_digit(byte)
            || (byte == b'.'
                && index + 1 < length
                && is_digit(source[index + 1]))
        {
            let start: usize = index;
            index = number_end(source, start, length);
            tokens = tokens.push(io::slice(source, start, index - start));
        } else if byte == b'\'' && !is_character_literal(source, index, length) {
            tokens = tokens.push(io::slice(source, index, 1));
            index += 1;
        } else if byte == b'"' || byte == b'\'' {
            let start: usize = index;
            let quote: u8 = byte;
            index += 1;
            while index < length && source[index] != quote {
                if source[index] == b'\\' && index + 1 < length {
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
