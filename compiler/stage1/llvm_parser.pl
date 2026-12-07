import std::io as io;
from std::collections import List;
from stage1::ast import ExprKind, StatementKind, ExprId, StmtId, BlockId, FunctionId, ParamId, TypeId;
from stage1::ast import Ast, ast_new, ast_mark_parse_error, type_id_is_none, ast_no_type, expr_id_is_none, ast_no_expression, statement_id_is_none;
from stage1::ast import block_id_is_none, ast_no_block, function_id_is_none, ast_intern_type, ast_add_expression, ast_expression_kind, ast_expression_text, ast_set_next_argument, ast_add_block, ast_append_statement;
from stage1::ast import ast_add_statement, ast_set_statement_target, ast_set_statement_for_initializer, ast_set_statement_for_step, ast_add_parameter, ast_append_parameter, ast_add_function, ast_set_function_return_type, ast_set_function_body, ast_first_function, llvm_token_is;
from stage1::ast import stmt_id, function_id;
from stage1::ast import expr_kind_integer, expr_kind_boolean, expr_kind_name, expr_kind_call, expr_kind_unary, expr_kind_binary;
from stage1::ast import statement_kind_invalid, statement_kind_let, statement_kind_mutable_let, statement_kind_assignment, statement_kind_pointer_assignment, statement_kind_return, statement_kind_if, statement_kind_while, statement_kind_for, statement_kind_loop, statement_kind_do_while, statement_kind_block, statement_kind_expression, statement_kind_break, statement_kind_continue;

priv func llvm_current(
    tokens: List<std::string>,
    position: List<usize>,
) -> std::string {
    if position.get(0) >= tokens.len() {
        return "";
    }
    return tokens.get(position.get(0));
}

priv func llvm_advance(position: List<usize>) {
    position.set(0, position.get(0) + 1);
}

priv func llvm_accept(
    tokens: List<std::string>,
    position: List<usize>,
    expected: std::string,
) -> bool {
    if !llvm_token_is(llvm_current(tokens, position), expected) {
        return false;
    }
    llvm_advance(position);
    return true;
}

priv func llvm_identifier_start(byte: u8) -> bool {
    return (byte >= b'A' && byte <= b'Z')
        || (byte >= b'a' && byte <= b'z')
        || byte == b'_';
}

priv func llvm_identifier_continue(byte: u8) -> bool {
    return llvm_identifier_start(byte) || (byte >= b'0' && byte <= b'9');
}

priv func llvm_is_identifier(value: std::string) -> bool {
    let length: usize = io::byte_length(value);
    if length == 0 || !llvm_identifier_start(value[0]) {
        return false;
    }
    mut index: usize = 1;
    while index < length {
        if !llvm_identifier_continue(value[index]) {
            return false;
        }
        index += 1;
    }
    return true;
}

priv func llvm_integer_digit(byte: u8) -> usize {
    if byte == b'0' { return 0; }
    if byte == b'1' { return 1; }
    if byte == b'2' { return 2; }
    if byte == b'3' { return 3; }
    if byte == b'4' { return 4; }
    if byte == b'5' { return 5; }
    if byte == b'6' { return 6; }
    if byte == b'7' { return 7; }
    if byte == b'8' { return 8; }
    if byte == b'9' { return 9; }
    if byte == b'a' || byte == b'A' { return 10; }
    if byte == b'b' || byte == b'B' { return 11; }
    if byte == b'c' || byte == b'C' { return 12; }
    if byte == b'd' || byte == b'D' { return 13; }
    if byte == b'e' || byte == b'E' { return 14; }
    if byte == b'f' || byte == b'F' { return 15; }
    return 16;
}

priv func llvm_integer_literal_value(value: std::string) -> std::string {
    let length: usize = io::byte_length(value);
    if length == 0 {
        return "";
    }

    mut base: usize = 10;
    mut index: usize = 0;
    if length > 2 && value[0] == b'0' {
        if value[1] == b'x' || value[1] == b'X' {
            base = 16;
            index = 2;
        } else if value[1] == b'b' || value[1] == b'B' {
            base = 2;
            index = 2;
        } else if value[1] == b'o' || value[1] == b'O' {
            base = 8;
            index = 2;
        }
    }

    let maximum: usize = ~io::byte_length("");
    mut number: usize = 0;
    mut digits: usize = 0;
    mut previous_was_separator: bool = false;
    while index < length {
        let byte: u8 = value[index];
        if byte == b'_' {
            if digits == 0 || previous_was_separator || index + 1 == length {
                return "";
            }
            previous_was_separator = true;
        } else {
            let digit: usize = llvm_integer_digit(byte);
            if digit >= base || number > (maximum - digit) / base {
                return "";
            }
            number = number * base + digit;
            digits += 1;
            previous_was_separator = false;
        }
        index += 1;
    }
    if digits == 0 {
        return "";
    }
    return io::format("{}", number);
}

priv func llvm_parse_type(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> TypeId {
    mut pointer_prefix: std::string = "";
    while llvm_accept(tokens, position, "*") {
        pointer_prefix = io::concat(pointer_prefix, "*");
    }
    let base_name: std::string = llvm_current(tokens, position);
    if !llvm_token_is(base_name, "i32")
        && !llvm_token_is(base_name, "i64")
        && !llvm_token_is(base_name, "u32")
        && !llvm_token_is(base_name, "u8")
        && !llvm_token_is(base_name, "usize")
        && !llvm_token_is(base_name, "isize")
        && !llvm_token_is(base_name, "bool")
    {
        return ast_no_type();
    }
    llvm_advance(position);
    return ast_intern_type(ast, io::concat(pointer_prefix, base_name));
}

priv func llvm_parse_function_return_type(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> TypeId {
    if llvm_accept(tokens, position, "void") {
        return ast_intern_type(ast, "void");
    }
    return llvm_parse_type(ast, tokens, position);
}

priv func llvm_operator_precedence(operator: std::string) -> i32 {
    if llvm_token_is(operator, "||") {
        return 1;
    }
    if llvm_token_is(operator, "&&") {
        return 2;
    }
    if llvm_token_is(operator, "|") {
        return 3;
    }
    if llvm_token_is(operator, "^") {
        return 4;
    }
    if llvm_token_is(operator, "&") {
        return 5;
    }
    if llvm_token_is(operator, "==") || llvm_token_is(operator, "!=") {
        return 6;
    }
    if llvm_token_is(operator, "<")
        || llvm_token_is(operator, "<=")
        || llvm_token_is(operator, ">")
        || llvm_token_is(operator, ">=")
    {
        return 7;
    }
    if llvm_token_is(operator, "<<")
        || llvm_token_is(operator, ">>")
        || llvm_token_is(operator, ">>>")
    {
        return 8;
    }
    if llvm_token_is(operator, "+") || llvm_token_is(operator, "-") {
        return 9;
    }
    if llvm_token_is(operator, "*")
        || llvm_token_is(operator, "/")
        || llvm_token_is(operator, "%")
    {
        return 10;
    }
    return 0;
}

priv func llvm_parse_atom(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> ExprId {
    if llvm_accept(tokens, position, "(") {
        let expression: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(expression) || !llvm_accept(tokens, position, ")") {
            return ast_no_expression();
        }
        return expression;
    }

    let value: std::string = llvm_current(tokens, position);
    let integer_value: std::string = llvm_integer_literal_value(value);
    if integer_value != "" {
        llvm_advance(position);
        return ast_add_expression(
            ast,
            expr_kind_integer(),
            integer_value,
            ast_no_expression(),
            ast_no_expression(),
            ast_no_expression()
        );
    }
    if !llvm_is_identifier(value) {
        return ast_no_expression();
    }
    llvm_advance(position);

    if llvm_token_is(value, "true") || llvm_token_is(value, "false") {
        return ast_add_expression(
            ast,
            expr_kind_boolean(),
            value,
            ast_no_expression(),
            ast_no_expression(),
            ast_no_expression()
        );
    }

    if !llvm_accept(tokens, position, "(") {
        return ast_add_expression(
            ast,
            expr_kind_name(),
            value,
            ast_no_expression(),
            ast_no_expression(),
            ast_no_expression()
        );
    }

    mut first_argument: ExprId = ast_no_expression();
    mut last_argument: ExprId = ast_no_expression();
    mut arguments_closed: bool = llvm_accept(tokens, position, ")");
    while !arguments_closed {
        let argument: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(argument) {
            return ast_no_expression();
        }
        if expr_id_is_none(first_argument) {
            first_argument = argument;
        } else {
            ast_set_next_argument(ast, last_argument, argument);
        }
        last_argument = argument;

        if llvm_accept(tokens, position, ",") {
            arguments_closed = llvm_accept(tokens, position, ")");
        } else {
            if !llvm_accept(tokens, position, ")") {
                return ast_no_expression();
            }
            arguments_closed = true;
        }
    }
    return ast_add_expression(
        ast,
        expr_kind_call(),
        value,
        ast_no_expression(),
        ast_no_expression(),
        first_argument
    );
}

priv func llvm_parse_primary(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> ExprId {
    mut value: ExprId = llvm_parse_atom(ast, tokens, position);
    if expr_id_is_none(value) {
        return ast_no_expression();
    }
    while llvm_accept(tokens, position, "[") {
        let index: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(index) || !llvm_accept(tokens, position, "]") {
            return ast_no_expression();
        }
        value = ast_add_expression(
            ast,
            expr_kind_binary(),
            "[]",
            value,
            index,
            ast_no_expression()
        );
    }
    return value;
}

priv func llvm_parse_unary(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> ExprId {
    let operator: std::string = llvm_current(tokens, position);
    if llvm_token_is(operator, "!") || llvm_token_is(operator, "-")
        || llvm_token_is(operator, "+") || llvm_token_is(operator, "~")
        || llvm_token_is(operator, "*")
    {
        llvm_advance(position);
        let operand: ExprId = llvm_parse_unary(ast, tokens, position);
        if expr_id_is_none(operand) {
            return ast_no_expression();
        }
        return ast_add_expression(
            ast,
            expr_kind_unary(),
            operator,
            operand,
            ast_no_expression(),
            ast_no_expression()
        );
    }
    return llvm_parse_primary(ast, tokens, position);
}

priv func llvm_parse_binary(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    minimum_precedence: i32,
) -> ExprId {
    mut left: ExprId = llvm_parse_unary(ast, tokens, position);
    if expr_id_is_none(left) {
        return ast_no_expression();
    }

    mut precedence: i32 = llvm_operator_precedence(
        llvm_current(tokens, position)
    );
    while precedence >= minimum_precedence && precedence > 0 {
        let operator: std::string = llvm_current(tokens, position);
        llvm_advance(position);
        let right: ExprId = llvm_parse_binary(
            ast,
            tokens,
            position,
            precedence + 1
        );
        if expr_id_is_none(right) {
            return ast_no_expression();
        }
        left = ast_add_expression(
            ast,
            expr_kind_binary(),
            operator,
            left,
            right,
            ast_no_expression()
        );
        precedence = llvm_operator_precedence(llvm_current(tokens, position));
    }
    return left;
}

priv func llvm_parse_expression(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> ExprId {
    return llvm_parse_binary(ast, tokens, position, 1);
}

priv func llvm_compound_assignment_operator(
    operator: std::string,
) -> std::string {
    if llvm_token_is(operator, "+=") {
        return "+";
    }
    if llvm_token_is(operator, "-=") {
        return "-";
    }
    if llvm_token_is(operator, "*=") {
        return "*";
    }
    if llvm_token_is(operator, "/=") {
        return "/";
    }
    if llvm_token_is(operator, "%=") {
        return "%";
    }
    if llvm_token_is(operator, "&=") {
        return "&";
    }
    if llvm_token_is(operator, "|=") {
        return "|";
    }
    if llvm_token_is(operator, "^=") {
        return "^";
    }
    if llvm_token_is(operator, "<<=") {
        return "<<";
    }
    if llvm_token_is(operator, ">>=") {
        return ">>";
    }
    if llvm_token_is(operator, ">>>=") {
        return ">>>";
    }
    return "";
}

priv func llvm_parse_pointer_assignment_clause(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    require_semicolon: bool,
) -> StmtId {
    let start: usize = position.get(0);
    let target: ExprId = llvm_parse_unary(ast, tokens, position);
    if expr_id_is_none(target) {
        position.set(0, start);
        return stmt_id(0);
    }

    let target_kind: ExprKind = ast_expression_kind(ast, target);
    let is_dereference: bool = target_kind == expr_kind_unary()
        && llvm_token_is(ast_expression_text(ast, target), "*");
    let is_index: bool = target_kind == expr_kind_binary()
        && llvm_token_is(ast_expression_text(ast, target), "[]");
    if !is_dereference && !is_index {
        position.set(0, start);
        return stmt_id(0);
    }
    if !llvm_accept(tokens, position, "=") {
        position.set(0, start);
        return stmt_id(0);
    }

    let value: ExprId = llvm_parse_expression(ast, tokens, position);
    if expr_id_is_none(value)
        || (require_semicolon && !llvm_accept(tokens, position, ";"))
    {
        return stmt_id(0);
    }
    let statement: StmtId = ast_add_statement(
        ast,
        statement_kind_pointer_assignment(),
        "",
        ast_no_type(),
        value,
        ast_no_block(),
        ast_no_block()
    );
    ast_set_statement_target(ast, statement, target);
    return statement;
}

priv func llvm_parse_assignment_clause(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    require_semicolon: bool,
) -> StmtId {
    let first_token: std::string = llvm_current(tokens, position);
    let second_index: usize = position.get(0) + 1;
    if llvm_token_is(first_token, "*")
        || (
            llvm_is_identifier(first_token)
            && second_index < tokens.len()
            && llvm_token_is(tokens.get(second_index), "[")
        )
    {
        return llvm_parse_pointer_assignment_clause(
            ast,
            tokens,
            position,
            require_semicolon
        );
    }

    let name: std::string = llvm_current(tokens, position);
    let operator_index: usize = position.get(0) + 1;
    if !llvm_is_identifier(name) || operator_index >= tokens.len() {
        return stmt_id(0);
    }

    let source_operator: std::string = tokens.get(operator_index);
    let compound_operator: std::string = llvm_compound_assignment_operator(
        source_operator
    );
    if !llvm_token_is(source_operator, "=") && compound_operator == "" {
        return stmt_id(0);
    }
    llvm_advance(position);
    llvm_advance(position);

    let right: ExprId = llvm_parse_expression(ast, tokens, position);
    if expr_id_is_none(right) {
        return stmt_id(0);
    }
    mut value: ExprId = right;
    if compound_operator != "" {
        let left: ExprId = ast_add_expression(
            ast,
            expr_kind_name(),
            name,
            ast_no_expression(),
            ast_no_expression(),
            ast_no_expression()
        );
        value = ast_add_expression(
            ast,
            expr_kind_binary(),
            compound_operator,
            left,
            right,
            ast_no_expression()
        );
    }
    if require_semicolon && !llvm_accept(tokens, position, ";") {
        return stmt_id(0);
    }
    return ast_add_statement(
        ast,
        statement_kind_assignment(),
        name,
        ast_no_type(),
        value,
        ast_no_block(),
        ast_no_block()
    );
}

priv func llvm_parse_for_clause(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    require_semicolon: bool,
) -> StmtId {
    mut declaration_kind: StatementKind = statement_kind_invalid();
    if llvm_accept(tokens, position, "let") {
        declaration_kind = statement_kind_let();
    } else if llvm_accept(tokens, position, "const") {
        declaration_kind = statement_kind_let();
    } else if llvm_accept(tokens, position, "mut") {
        declaration_kind = statement_kind_mutable_let();
    }

    if declaration_kind != statement_kind_invalid() {
        let name: std::string = llvm_current(tokens, position);
        if !llvm_is_identifier(name) {
            return stmt_id(0);
        }
        llvm_advance(position);

        mut type_id: TypeId = ast_no_type();
        if llvm_accept(tokens, position, ":") {
            type_id = llvm_parse_type(ast, tokens, position);
            if type_id_is_none(type_id) {
                return stmt_id(0);
            }
        }
        mut expression: ExprId = ast_no_expression();
        if llvm_accept(tokens, position, "=") {
            expression = llvm_parse_expression(ast, tokens, position);
            if expr_id_is_none(expression) {
                return stmt_id(0);
            }
        } else if declaration_kind != statement_kind_mutable_let()
            || type_id_is_none(type_id)
        {
            return stmt_id(0);
        }
        if require_semicolon && !llvm_accept(tokens, position, ";") {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            declaration_kind,
            name,
            type_id,
            expression,
            ast_no_block(),
            ast_no_block()
        );
    }

    let assignment: StmtId = llvm_parse_assignment_clause(
        ast,
        tokens,
        position,
        require_semicolon
    );
    if !statement_id_is_none(assignment) {
        return assignment;
    }

    let expression: ExprId = llvm_parse_expression(ast, tokens, position);
    if expr_id_is_none(expression) {
        return stmt_id(0);
    }
    if require_semicolon && !llvm_accept(tokens, position, ";") {
        return stmt_id(0);
    }
    return ast_add_statement(
        ast,
        statement_kind_expression(),
        "",
        ast_no_type(),
        expression,
        ast_no_block(),
        ast_no_block()
    );
}

priv func llvm_parse_statement(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    current_block: BlockId,
) -> StmtId {
    mut loop_label: std::string = "";
    if llvm_token_is(llvm_current(tokens, position), "'") {
        let label_index: usize = position.get(0) + 1;
        let loop_index: usize = position.get(0) + 2;
        if loop_index < tokens.len()
            && llvm_is_identifier(tokens.get(label_index))
            && (
                llvm_token_is(tokens.get(loop_index), "while")
                || llvm_token_is(tokens.get(loop_index), "for")
                || llvm_token_is(tokens.get(loop_index), "loop")
                || llvm_token_is(tokens.get(loop_index), "do")
            )
        {
            loop_label = tokens.get(label_index);
            llvm_advance(position);
            llvm_advance(position);
        }
    }

    mut declaration_kind: StatementKind = statement_kind_invalid();
    if llvm_accept(tokens, position, "let") {
        declaration_kind = statement_kind_let();
    } else if llvm_accept(tokens, position, "const") {
        declaration_kind = statement_kind_let();
    } else if llvm_accept(tokens, position, "mut") {
        declaration_kind = statement_kind_mutable_let();
    }
    if declaration_kind != statement_kind_invalid() {
        let name: std::string = llvm_current(tokens, position);
        if !llvm_is_identifier(name) {
            return stmt_id(0);
        }
        llvm_advance(position);

        mut type_id: TypeId = ast_no_type();
        if llvm_accept(tokens, position, ":") {
            type_id = llvm_parse_type(ast, tokens, position);
            if type_id_is_none(type_id) {
                return stmt_id(0);
            }
        }
        mut expression: ExprId = ast_no_expression();
        if llvm_accept(tokens, position, "=") {
            expression = llvm_parse_expression(ast, tokens, position);
            if expr_id_is_none(expression) {
                return stmt_id(0);
            }
        } else if declaration_kind != statement_kind_mutable_let()
            || type_id_is_none(type_id)
        {
            return stmt_id(0);
        }
        if !llvm_accept(tokens, position, ";") {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            declaration_kind,
            name,
            type_id,
            expression,
            ast_no_block(),
            ast_no_block()
        );
    }

    let assignment: StmtId = llvm_parse_assignment_clause(
        ast,
        tokens,
        position,
        true
    );
    if !statement_id_is_none(assignment) {
        return assignment;
    }

    if llvm_accept(tokens, position, "return") {
        mut expression: ExprId = ast_no_expression();
        if !llvm_accept(tokens, position, ";") {
            expression = llvm_parse_expression(ast, tokens, position);
            if expr_id_is_none(expression)
                || !llvm_accept(tokens, position, ";")
            {
                return stmt_id(0);
            }
        }
        return ast_add_statement(
            ast,
            statement_kind_return(),
            "",
            ast_no_type(),
            expression,
            ast_no_block(),
            ast_no_block()
        );
    }

    if llvm_accept(tokens, position, "if") {
        let condition: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(condition) {
            return stmt_id(0);
        }
        let body: BlockId = llvm_parse_branch_block(
            ast,
            tokens,
            position,
            current_block
        );
        if block_id_is_none(body) {
            return stmt_id(0);
        }
        mut else_body: BlockId = ast_no_block();
        if llvm_accept(tokens, position, "else") {
            else_body = llvm_parse_branch_block(
                ast,
                tokens,
                position,
                current_block
            );
            if block_id_is_none(else_body) {
                return stmt_id(0);
            }
        }
        return ast_add_statement(
            ast,
            statement_kind_if(),
            "",
            ast_no_type(),
            condition,
            body,
            else_body
        );
    }

    if llvm_accept(tokens, position, "while") {
        let condition: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(condition) {
            return stmt_id(0);
        }
        let body: BlockId = llvm_parse_branch_block(
            ast,
            tokens,
            position,
            current_block
        );
        if block_id_is_none(body) {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_while(),
            loop_label,
            ast_no_type(),
            condition,
            body,
            ast_no_block()
        );
    }

    if llvm_accept(tokens, position, "for") {
        if !llvm_accept(tokens, position, "(") {
            return stmt_id(0);
        }

        let loop_scope: BlockId = ast_add_block(ast, current_block);
        mut initializer: StmtId = stmt_id(0);
        if !llvm_accept(tokens, position, ";") {
            initializer = llvm_parse_for_clause(
                ast,
                tokens,
                position,
                true
            );
            if statement_id_is_none(initializer) {
                return stmt_id(0);
            }
        }

        mut condition: ExprId = ast_no_expression();
        if !llvm_accept(tokens, position, ";") {
            condition = llvm_parse_expression(ast, tokens, position);
            if expr_id_is_none(condition) || !llvm_accept(tokens, position, ";") {
                return stmt_id(0);
            }
        }

        mut step: StmtId = stmt_id(0);
        if !llvm_accept(tokens, position, ")") {
            step = llvm_parse_for_clause(
                ast,
                tokens,
                position,
                false
            );
            if statement_id_is_none(step) || !llvm_accept(tokens, position, ")") {
                return stmt_id(0);
            }
        }

        let body: BlockId = llvm_parse_branch_block(
            ast,
            tokens,
            position,
            loop_scope
        );
        if block_id_is_none(body) {
            return stmt_id(0);
        }
        let statement: StmtId = ast_add_statement(
            ast,
            statement_kind_for(),
            loop_label,
            ast_no_type(),
            condition,
            body,
            ast_no_block()
        );
        ast_set_statement_for_initializer(ast, statement, initializer);
        ast_set_statement_for_step(ast, statement, step);
        return statement;
    }

    if llvm_accept(tokens, position, "loop") {
        let body: BlockId = llvm_parse_branch_block(
            ast,
            tokens,
            position,
            current_block
        );
        if block_id_is_none(body) {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_loop(),
            loop_label,
            ast_no_type(),
            ast_no_expression(),
            body,
            ast_no_block()
        );
    }

    if llvm_accept(tokens, position, "do") {
        let body: BlockId = llvm_parse_branch_block(
            ast,
            tokens,
            position,
            current_block
        );
        if block_id_is_none(body) || !llvm_accept(tokens, position, "while") {
            return stmt_id(0);
        }
        let condition: ExprId = llvm_parse_expression(ast, tokens, position);
        if expr_id_is_none(condition) || !llvm_accept(tokens, position, ";") {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_do_while(),
            loop_label,
            ast_no_type(),
            condition,
            body,
            ast_no_block()
        );
    }

    if llvm_accept(tokens, position, "break") {
        mut label: std::string = "";
        if llvm_accept(tokens, position, "'") {
            label = llvm_current(tokens, position);
            if !llvm_is_identifier(label) {
                return stmt_id(0);
            }
            llvm_advance(position);
        }
        if !llvm_accept(tokens, position, ";") {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_break(),
            label,
            ast_no_type(),
            ast_no_expression(),
            ast_no_block(),
            ast_no_block()
        );
    }

    if llvm_accept(tokens, position, "continue") {
        mut label: std::string = "";
        if llvm_accept(tokens, position, "'") {
            label = llvm_current(tokens, position);
            if !llvm_is_identifier(label) {
                return stmt_id(0);
            }
            llvm_advance(position);
        }
        if !llvm_accept(tokens, position, ";") {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_continue(),
            label,
            ast_no_type(),
            ast_no_expression(),
            ast_no_block(),
            ast_no_block()
        );
    }

    if llvm_token_is(llvm_current(tokens, position), "{") {
        let body: BlockId = llvm_parse_block(
            ast,
            tokens,
            position,
            current_block
        );
        if block_id_is_none(body) {
            return stmt_id(0);
        }
        return ast_add_statement(
            ast,
            statement_kind_block(),
            "",
            ast_no_type(),
            ast_no_expression(),
            body,
            ast_no_block()
        );
    }

    let expression: ExprId = llvm_parse_expression(ast, tokens, position);
    if expr_id_is_none(expression) || !llvm_accept(tokens, position, ";") {
        return stmt_id(0);
    }
    return ast_add_statement(
        ast,
        statement_kind_expression(),
        "",
        ast_no_type(),
        expression,
        ast_no_block(),
        ast_no_block()
    );
}

priv func llvm_parse_branch_block(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    parent: BlockId,
) -> BlockId {
    if llvm_token_is(llvm_current(tokens, position), "{") {
        return llvm_parse_block(ast, tokens, position, parent);
    }
    let block: BlockId = ast_add_block(ast, parent);
    let statement: StmtId = llvm_parse_statement(ast, tokens, position, block);
    if statement_id_is_none(statement) {
        return ast_no_block();
    }
    ast_append_statement(ast, block, statement);
    return block;
}

priv func llvm_parse_block(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
    parent: BlockId,
) -> BlockId {
    if !llvm_accept(tokens, position, "{") {
        return ast_no_block();
    }
    let block: BlockId = ast_add_block(ast, parent);
    while position.get(0) < tokens.len()
        && !llvm_token_is(llvm_current(tokens, position), "}")
    {
        let before: usize = position.get(0);
        let statement: StmtId = llvm_parse_statement(
            ast,
            tokens,
            position,
            block
        );
        if statement_id_is_none(statement) || position.get(0) == before {
            return ast_no_block();
        }
        ast_append_statement(ast, block, statement);
    }
    if !llvm_accept(tokens, position, "}") {
        return ast_no_block();
    }
    return block;
}

priv func llvm_parse_function(
    ast: Ast,
    tokens: List<std::string>,
    position: List<usize>,
) -> FunctionId {
    if !llvm_accept(tokens, position, "func") {
        let has_visibility: bool = llvm_accept(tokens, position, "pub")
            || llvm_accept(tokens, position, "priv")
            || llvm_accept(tokens, position, "prot");
        if !has_visibility || !llvm_accept(tokens, position, "func") {
            return function_id(0);
        }
    }
    let name: std::string = llvm_current(tokens, position);
    if !llvm_is_identifier(name) {
        return function_id(0);
    }
    llvm_advance(position);

    let function: FunctionId = ast_add_function(
        ast,
        name,
        ast_no_type(),
        ast_no_block()
    );
    if !llvm_accept(tokens, position, "(") {
        return function_id(0);
    }

    mut parameters_closed: bool = llvm_accept(tokens, position, ")");
    while !parameters_closed {
        let parameter_name: std::string = llvm_current(tokens, position);
        if !llvm_is_identifier(parameter_name) {
            return function_id(0);
        }
        llvm_advance(position);
        if !llvm_accept(tokens, position, ":") {
            return function_id(0);
        }
        let parameter_type: TypeId = llvm_parse_type(ast, tokens, position);
        if type_id_is_none(parameter_type) {
            return function_id(0);
        }
        let parameter: ParamId = ast_add_parameter(
            ast,
            parameter_name,
            parameter_type
        );
        ast_append_parameter(ast, function, parameter);

        if llvm_accept(tokens, position, ",") {
            parameters_closed = llvm_accept(tokens, position, ")");
        } else {
            if !llvm_accept(tokens, position, ")") {
                return function_id(0);
            }
            parameters_closed = true;
        }
    }

    mut return_type: TypeId = ast_intern_type(ast, "void");
    if llvm_accept(tokens, position, "->") {
        return_type = llvm_parse_function_return_type(
            ast,
            tokens,
            position
        );
        if type_id_is_none(return_type) {
            return function_id(0);
        }
    }
    ast_set_function_return_type(ast, function, return_type);

    let body: BlockId = llvm_parse_block(
        ast,
        tokens,
        position,
        ast_no_block()
    );
    if block_id_is_none(body) {
        return function_id(0);
    }
    ast_set_function_body(ast, function, body);
    return function;
}

pub func llvm_parse_ast(tokens: List<std::string>) -> Ast {
    mut ast: Ast = ast_new();
    mut position: List<usize> = null;
    position = position.push(0);

    while position.get(0) < tokens.len() {
        let before: usize = position.get(0);
        let function: FunctionId = llvm_parse_function(ast, tokens, position);
        if function_id_is_none(function) || position.get(0) == before {
            ast_mark_parse_error(ast, position.get(0));
            return ast;
        }
    }
    if function_id_is_none(ast_first_function(ast)) {
        ast_mark_parse_error(ast, position.get(0));
    }
    return ast;
}

