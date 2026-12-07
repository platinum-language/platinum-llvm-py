import std::io as io;
from std::collections import List;

priv func token_is(value: std::string, expected: std::string) -> bool {
    let value_length: usize = io::byte_length(value);
    if value_length != io::byte_length(expected) {
        return false;
    }

    mut index: usize = 0;
    while index < value_length {
        if value[index] != expected[index] {
            return false;
        }
        index += 1;
    }
    return true;
}

priv func is_identifier_start(byte: u8) -> bool {
    return (byte >= 65u8 && byte <= 90u8)
        || (byte >= 97u8 && byte <= 122u8)
        || byte == 95u8
        || byte >= 128u8;
}

priv func is_identifier_continue(byte: u8) -> bool {
    return is_identifier_start(byte) || (byte >= 48u8 && byte <= 57u8);
}

priv func is_identifier(value: std::string) -> bool {
    let length: usize = io::byte_length(value);
    if length == 0 || !is_identifier_start(value[0]) {
        return false;
    }

    mut index: usize = 1;
    while index < length {
        if !is_identifier_continue(value[index]) {
            return false;
        }
        index += 1;
    }
    return true;
}

priv func is_byte_literal(value: std::string) -> bool {
    return io::byte_length(value) >= 3
        && token_is(io::slice(value, 0, 2), "b'");
}

priv func current(
    tokens: List<std::string>,
    position: List<usize>,
) -> std::string {
    if position.get(0) >= tokens.len() {
        return "";
    }
    return tokens.get(position.get(0));
}

priv func advance(position: List<usize>) {
    position.set(0, position.get(0) + 1);
}

priv func accept(
    tokens: List<std::string>,
    position: List<usize>,
    expected: std::string,
) -> bool {
    if !token_is(current(tokens, position), expected) {
        return false;
    }
    advance(position);
    return true;
}

priv func parse_qualified_name(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !is_identifier(current(tokens, position)) {
        return false;
    }
    advance(position);

    while accept(tokens, position, "::") {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
    }
    return true;
}

priv func skip_balanced_group(
    tokens: List<std::string>,
    position: List<usize>,
    opening: std::string,
    closing: std::string,
) -> bool {
    if !accept(tokens, position, opening) {
        return false;
    }

    mut depth: usize = 1;
    while depth > 0 {
        let token: std::string = current(tokens, position);
        if token == "" {
            return false;
        }
        advance(position);
        if token_is(token, opening) {
            depth += 1;
        } else if token_is(token, closing) {
            depth -= 1;
        }
    }
    return true;
}

priv func skip_attributes(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    mut valid: bool = true;
    while valid && accept(tokens, position, "@") {
        valid = parse_qualified_name(tokens, position);
        if valid && token_is(current(tokens, position), "(") {
            valid = skip_balanced_group(tokens, position, "(", ")");
        }
    }
    return valid;
}

priv func parse_type(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if accept(tokens, position, "*") || accept(tokens, position, "&") {
        return parse_type(tokens, position);
    }

    if accept(tokens, position, "[") {
        if !parse_type(tokens, position) {
            return false;
        }
        if accept(tokens, position, ";") {
            if !parse_expression(tokens, position) {
                return false;
            }
        }
        return accept(tokens, position, "]");
    }

    if !parse_qualified_name(tokens, position) {
        return false;
    }

    if accept(tokens, position, "<") {
        if !parse_type(tokens, position) {
            return false;
        }
        while accept(tokens, position, ",") {
            if !parse_type(tokens, position) {
                return false;
            }
        }
        if !accept(tokens, position, ">") {
            return false;
        }
    }

    while accept(tokens, position, "|") {
        if !parse_type(tokens, position) {
            return false;
        }
    }
    return true;
}

priv func parse_primary(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if accept(tokens, position, "(") {
        if !parse_expression(tokens, position)
            || !accept(tokens, position, ")")
        {
            return false;
        }
    } else if accept(tokens, position, "$") {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
    } else {
        let value: std::string = current(tokens, position);
        let length: usize = io::byte_length(value);
        if length == 0 {
            return false;
        }

        if is_byte_literal(value)
            || value[0] == 34u8
            || value[0] == 39u8
            || (value[0] >= 48u8 && value[0] <= 57u8)
        {
            advance(position);
        } else if is_identifier(value) {
            advance(position);
        } else {
            return false;
        }
    }

    mut keep_parsing: bool = true;
    while keep_parsing {
        if accept(tokens, position, "(") {
            mut arguments_closed: bool = accept(tokens, position, ")");
            while !arguments_closed {
                if !parse_expression(tokens, position) {
                    return false;
                }
                if accept(tokens, position, ",") {
                    arguments_closed = accept(tokens, position, ")");
                } else {
                    if !accept(tokens, position, ")") {
                        return false;
                    }
                    arguments_closed = true;
                }
            }
        } else if accept(tokens, position, "[") {
            if !parse_expression(tokens, position)
                || !accept(tokens, position, "]")
            {
                return false;
            }
        } else if accept(tokens, position, ".")
            || accept(tokens, position, "::")
        {
            if !is_identifier(current(tokens, position)) {
                return false;
            }
            advance(position);
        } else {
            keep_parsing = false;
        }
    }
    return true;
}

priv func parse_unary(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if accept(tokens, position, "!")
        || accept(tokens, position, "~")
        || accept(tokens, position, "+")
        || accept(tokens, position, "-")
        || accept(tokens, position, "*")
        || accept(tokens, position, "&")
    {
        return parse_unary(tokens, position);
    }
    return parse_primary(tokens, position);
}

priv func precedence(operator: std::string) -> i32 {
    if token_is(operator, "=")
        || token_is(operator, "+=")
        || token_is(operator, "-=")
        || token_is(operator, "*=")
        || token_is(operator, "/=")
        || token_is(operator, "%=")
        || token_is(operator, "&=")
        || token_is(operator, "|=")
        || token_is(operator, "^=")
        || token_is(operator, "<<=")
        || token_is(operator, ">>=")
        || token_is(operator, ">>>=")
    {
        return 1;
    }
    if token_is(operator, "||") {
        return 2;
    }
    if token_is(operator, "&&") {
        return 3;
    }
    if token_is(operator, "|") {
        return 4;
    }
    if token_is(operator, "^") {
        return 5;
    }
    if token_is(operator, "&") {
        return 6;
    }
    if token_is(operator, "==") || token_is(operator, "!=") {
        return 7;
    }
    if token_is(operator, "<")
        || token_is(operator, "<=")
        || token_is(operator, ">")
        || token_is(operator, ">=")
    {
        return 8;
    }
    if token_is(operator, "<<")
        || token_is(operator, ">>")
        || token_is(operator, ">>>")
    {
        return 9;
    }
    if token_is(operator, "+") || token_is(operator, "-") {
        return 10;
    }
    if token_is(operator, "*")
        || token_is(operator, "/")
        || token_is(operator, "%")
    {
        return 11;
    }
    return 0;
}

priv func parse_binary(
    tokens: List<std::string>,
    position: List<usize>,
    minimum_precedence: i32,
) -> bool {
    if !parse_unary(tokens, position) {
        return false;
    }

    mut operator_precedence: i32 = precedence(current(tokens, position));
    while operator_precedence >= minimum_precedence && operator_precedence > 0 {
        let right_associative: bool = operator_precedence == 1;
        advance(position);
        mut next_minimum: i32 = operator_precedence + 1;
        if right_associative {
            next_minimum = operator_precedence;
        }
        if !parse_binary(tokens, position, next_minimum) {
            return false;
        }
        operator_precedence = precedence(current(tokens, position));
    }
    return true;
}

priv func parse_expression(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !parse_binary(tokens, position, 1) {
        return false;
    }
    if accept(tokens, position, "?") {
        if !parse_expression(tokens, position)
            || !accept(tokens, position, ":")
        {
            return false;
        }
        return parse_expression(tokens, position);
    }
    return true;
}

priv func parse_parameters(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "(") {
        return false;
    }
    if accept(tokens, position, ")") {
        return true;
    }

    mut parse_more: bool = true;
    while parse_more {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
        if !accept(tokens, position, ":")
            || !parse_type(tokens, position)
        {
            return false;
        }
        if accept(tokens, position, "=") && !parse_expression(tokens, position) {
            return false;
        }
        if accept(tokens, position, ",") {
            if accept(tokens, position, ")") {
                return true;
            }
        } else {
            parse_more = false;
        }
    }
    return accept(tokens, position, ")");
}

priv func parse_block(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "{") {
        return false;
    }

    mut valid: bool = true;
    while valid && !token_is(current(tokens, position), "}") {
        if position.get(0) >= tokens.len() {
            return false;
        }
        let previous_position: usize = position.get(0);
        valid = parse_statement(tokens, position);
        if valid && position.get(0) == previous_position {
            return false;
        }
    }
    return valid && accept(tokens, position, "}");
}

priv func parse_function(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "func")
        || !is_identifier(current(tokens, position))
    {
        return false;
    }
    advance(position);

    if !parse_parameters(tokens, position) {
        return false;
    }
    if accept(tokens, position, "->") && !parse_type(tokens, position) {
        return false;
    }
    if accept(tokens, position, ";") {
        return true;
    }
    return parse_block(tokens, position);
}

priv func parse_struct(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "struct")
        || !is_identifier(current(tokens, position))
    {
        return false;
    }
    advance(position);
    if !accept(tokens, position, "{") {
        return false;
    }

    mut valid: bool = true;
    while valid && !token_is(current(tokens, position), "}") {
        if position.get(0) >= tokens.len() {
            return false;
        }
        if token_is(current(tokens, position), "mut")
            || token_is(current(tokens, position), "let")
            || token_is(current(tokens, position), "const")
        {
            advance(position);
        }
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
        valid = accept(tokens, position, ":")
            && parse_type(tokens, position);
        if valid && accept(tokens, position, ",") {
            continue;
        }
        if valid && !token_is(current(tokens, position), "}") {
            valid = false;
        }
    }
    return valid && accept(tokens, position, "}");
}

priv func parse_enum(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "enum")
        || !is_identifier(current(tokens, position))
    {
        return false;
    }
    advance(position);
    if accept(tokens, position, "<") {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
        while accept(tokens, position, ",") {
            if !is_identifier(current(tokens, position)) {
                return false;
            }
            advance(position);
        }
        if !accept(tokens, position, ">") {
            return false;
        }
    }
    if !accept(tokens, position, "{") {
        return false;
    }

    mut valid: bool = true;
    mut expect_variant: bool = true;
    while valid && !token_is(current(tokens, position), "}") {
        if !expect_variant || !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
        if accept(tokens, position, "(") {
            if !token_is(current(tokens, position), ")") {
                valid = parse_type(tokens, position);
                while valid && accept(tokens, position, ",") {
                    valid = parse_type(tokens, position);
                }
            }
            valid = valid && accept(tokens, position, ")");
        }
        if valid && accept(tokens, position, "=") {
            valid = parse_expression(tokens, position);
        }
        if !valid {
            return false;
        }
        expect_variant = accept(tokens, position, ",");
        if !expect_variant && !token_is(current(tokens, position), "}") {
            return false;
        }
    }
    return valid && accept(tokens, position, "}");
}

priv func parse_class(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "class")
        || !is_identifier(current(tokens, position))
    {
        return false;
    }
    advance(position);
    if accept(tokens, position, "<") {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
        while accept(tokens, position, ",") {
            if !is_identifier(current(tokens, position)) {
                return false;
            }
            advance(position);
        }
        if !accept(tokens, position, ">") {
            return false;
        }
    }
    if accept(tokens, position, ":") {
        if !parse_type(tokens, position) {
            return false;
        }
        while accept(tokens, position, ",") {
            if !parse_type(tokens, position) {
                return false;
            }
        }
    }
    return parse_block(tokens, position);
}

priv func parse_macro(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !accept(tokens, position, "macro")
        || !is_identifier(current(tokens, position))
    {
        return false;
    }
    advance(position);
    return skip_balanced_group(tokens, position, "(", ")")
        && skip_balanced_group(tokens, position, "{", "}");
}

priv func parse_import(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if accept(tokens, position, "import") {
        if !parse_qualified_name(tokens, position) {
            return false;
        }
        if accept(tokens, position, "as") {
            if !is_identifier(current(tokens, position)) {
                return false;
            }
            advance(position);
        }
        return accept(tokens, position, ";");
    }

    if !accept(tokens, position, "from")
        || !parse_qualified_name(tokens, position)
        || !accept(tokens, position, "import")
    {
        return false;
    }
    if !is_identifier(current(tokens, position)) {
        return false;
    }
    advance(position);
    while accept(tokens, position, ",") {
        if !is_identifier(current(tokens, position)) {
            return false;
        }
        advance(position);
    }
    return accept(tokens, position, ";");
}

priv func parse_variable(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    advance(position);
    if !is_identifier(current(tokens, position)) {
        return false;
    }
    advance(position);

    let has_type: bool = accept(tokens, position, ":");
    if has_type && !parse_type(tokens, position) {
        return false;
    }
    let has_value: bool = accept(tokens, position, "=");
    if has_value && !parse_expression(tokens, position) {
        return false;
    }
    return (has_type || has_value) && accept(tokens, position, ";");
}

priv func parse_return(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    advance(position);
    if accept(tokens, position, ";") {
        return true;
    }
    return parse_expression(tokens, position)
        && accept(tokens, position, ";");
}

priv func parse_if(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    advance(position);
    if !parse_expression(tokens, position)
        || !parse_statement(tokens, position)
    {
        return false;
    }
    if accept(tokens, position, "else") {
        return parse_statement(tokens, position);
    }
    return true;
}

priv func parse_while(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    advance(position);
    return parse_expression(tokens, position)
        && parse_statement(tokens, position);
}

priv func parse_statement(
    tokens: List<std::string>,
    position: List<usize>,
) -> bool {
    if !skip_attributes(tokens, position) {
        return false;
    }
    let token: std::string = current(tokens, position);
    if token_is(token, "{") {
        return parse_block(tokens, position);
    }
    if token_is(token, "pub") || token_is(token, "priv") || token_is(token, "prot") {
        advance(position);
        let member: std::string = current(tokens, position);
        if token_is(member, "func") {
            return parse_function(tokens, position);
        }
        if token_is(member, "class") {
            return parse_class(tokens, position);
        }
        if token_is(member, "enum") {
            return parse_enum(tokens, position);
        }
        if token_is(member, "macro") {
            return parse_macro(tokens, position);
        }
        if token_is(member, "let") || token_is(member, "mut") || token_is(member, "const") {
            return parse_variable(tokens, position);
        }
        return parse_struct(tokens, position);
    }
    if token_is(token, "func") {
        return parse_function(tokens, position);
    }
    if token_is(token, "struct") {
        return parse_struct(tokens, position);
    }
    if token_is(token, "enum") {
        return parse_enum(tokens, position);
    }
    if token_is(token, "class") {
        return parse_class(tokens, position);
    }
    if token_is(token, "macro") {
        return parse_macro(tokens, position);
    }
    if token_is(token, "import") || token_is(token, "from") {
        return parse_import(tokens, position);
    }
    if token_is(token, "let") || token_is(token, "mut") || token_is(token, "const") {
        return parse_variable(tokens, position);
    }
    if token_is(token, "return") {
        return parse_return(tokens, position);
    }
    if token_is(token, "if") {
        return parse_if(tokens, position);
    }
    if token_is(token, "while") {
        return parse_while(tokens, position);
    }
    if token_is(token, "break") || token_is(token, "continue") {
        advance(position);
        return accept(tokens, position, ";");
    }
    if !parse_expression(tokens, position) {
        return false;
    }
    return accept(tokens, position, ";");
}

pub func parse(tokens: List<std::string>) -> List<usize> {
    mut position: List<usize> = null;
    position = position.push(0);

    mut valid: bool = true;
    while valid && position.get(0) < tokens.len() {
        let previous_position: usize = position.get(0);
        valid = parse_statement(tokens, position);
        if valid && position.get(0) == previous_position {
            valid = false;
        }
    }

    mut result: List<usize> = null;
    if valid {
        result = result.push(1);
    } else {
        result = result.push(0);
    }
    result = result.push(position.get(0));
    return result;
}
