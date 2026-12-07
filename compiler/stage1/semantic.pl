import std::io as io;
from std::collections import List;
from stage1::ast import ExprKind, StatementKind, ExprId, StmtId, BlockId, FunctionId, ParamId, TypeId;
from stage1::ast import LocalId, Ast, type_id_is_none, type_id_equal, ast_no_type, expr_id_is_none, statement_id_is_none, block_id_is_none;
from stage1::ast import function_id_is_none, parameter_id_is_none, ast_intern_type, ast_type_name, ast_expression_kind, ast_expression_text, ast_expression_left, ast_expression_right;
from stage1::ast import ast_expression_first_argument, ast_expression_next_argument, ast_first_statement, ast_block_parent, ast_statement_kind, ast_statement_name, ast_statement_type, ast_statement_expression, ast_statement_target;
from stage1::ast import ast_statement_body, ast_statement_else_body, ast_statement_for_initializer, ast_statement_for_step, ast_statement_label, ast_statement_next, ast_first_parameter, ast_parameter_name, ast_parameter_type, ast_parameter_next, ast_first_function;
from stage1::ast import ast_next_function, ast_function_name, ast_function_return_type, ast_function_body, llvm_token_is;
from stage1::ast import expr_kind_integer, expr_kind_boolean, expr_kind_name, expr_kind_unary, expr_kind_binary, expr_kind_call;
from stage1::ast import statement_kind_let, statement_kind_mutable_let, statement_kind_assignment, statement_kind_pointer_assignment, statement_kind_return, statement_kind_if, statement_kind_while, statement_kind_for, statement_kind_loop, statement_kind_do_while, statement_kind_block, statement_kind_expression, statement_kind_break, statement_kind_continue;
from stage1::ast import local_id, type_id, function_id, param_id, stmt_id;

pub struct SemanticModel {
    errors: List<std::string>,
    loop_depth: List<usize>,
    loop_labels: List<std::string>,
    local_names: List<std::string>,
    local_types: List<usize>,
    local_mutable: List<usize>,
    local_initialized: List<usize>,
    local_functions: List<usize>,
    local_blocks: List<usize>,
    local_statements: List<usize>,
    local_parameters: List<usize>,
}

priv func semantic_new() -> SemanticModel {
    mut errors: List<std::string> = null;
    mut loop_depth: List<usize> = null;
    mut loop_labels: List<std::string> = null;
    mut local_names: List<std::string> = null;
    mut local_types: List<usize> = null;
    mut local_mutable: List<usize> = null;
    mut local_initialized: List<usize> = null;
    mut local_functions: List<usize> = null;
    mut local_blocks: List<usize> = null;
    mut local_statements: List<usize> = null;
    mut local_parameters: List<usize> = null;
    errors = errors.push("");
    loop_depth = loop_depth.push(0);
    loop_labels = loop_labels.push("");
    local_names = local_names.push("");
    local_types = local_types.push(0);
    local_mutable = local_mutable.push(0);
    local_initialized = local_initialized.push(0);
    local_functions = local_functions.push(0);
    local_blocks = local_blocks.push(0);
    local_statements = local_statements.push(0);
    local_parameters = local_parameters.push(0);
    return SemanticModel(
        errors,
        loop_depth,
        loop_labels,
        local_names,
        local_types,
        local_mutable,
        local_initialized,
        local_functions,
        local_blocks,
        local_statements,
        local_parameters
    );
}

pub func semantic_has_error(model: SemanticModel) -> bool {
    return model.errors.len() > 1;
}

priv func semantic_record_error(
    model: SemanticModel,
    message: std::string,
) {
    if !semantic_has_error(model) {
        model.errors.push(message);
    }
}

priv func semantic_check_loop_control(
    model: SemanticModel,
    label: std::string,
    control: std::string,
) {
    let depth: usize = model.loop_depth.get(0);
    if depth == 0 {
        semantic_record_error(
            model,
            io::format("{} outside loop", control)
        );
        return;
    }

    if label != "" {
        mut index: usize = depth;
        mut found: bool = false;
        while index > 0 {
            if llvm_token_is(model.loop_labels.get(index), label) {
                found = true;
            }
            index -= 1;
        }
        if !found {
            semantic_record_error(
                model,
                io::format("unknown loop label '{}'", label)
            );
        }
    }
}

priv func semantic_push_loop(model: SemanticModel, label: std::string) {
    let depth: usize = model.loop_depth.get(0) + 1;
    model.loop_depth.set(0, depth);
    while model.loop_labels.len() <= depth {
        model.loop_labels.push("");
    }
    model.loop_labels.set(depth, label);
}

priv func semantic_pop_loop(model: SemanticModel) {
    model.loop_depth.set(0, model.loop_depth.get(0) - 1);
}

priv func semantic_check_for_clause(
    ast: Ast,
    model: SemanticModel,
    statement: StmtId,
    function: FunctionId,
    scope: BlockId,
) {
    if statement_id_is_none(statement) {
        return;
    }

    let kind: StatementKind = ast_statement_kind(ast, statement);
    if kind == statement_kind_let() || kind == statement_kind_mutable_let() {
        let name: std::string = ast_statement_name(ast, statement);
        if !local_id_is_none(semantic_local_in_block(model, name, function, scope)) {
            semantic_record_error(
                model,
                io::format("duplicate local '{}'", name)
            );
            return;
        }

        mut declared_type: TypeId = ast_statement_type(ast, statement);
        let expression: ExprId = ast_statement_expression(ast, statement);
        let initialized: bool = !expr_id_is_none(expression);
        if initialized {
            let value_type: TypeId = semantic_expression_type(
                ast,
                model,
                expression,
                function,
                scope
            );
            if semantic_has_error(model) {
                return;
            }
            if type_id_is_none(declared_type) {
                declared_type = value_type;
            } else if !semantic_expression_matches_type(
                ast,
                expression,
                value_type,
                declared_type
            ) {
                semantic_record_error(
                    model,
                    io::format("initializer type mismatch for local '{}'", name)
                );
                return;
            }
        } else if type_id_is_none(declared_type)
            || kind != statement_kind_mutable_let()
        {
            semantic_record_error(
                model,
                io::format("local '{}' requires a mutable declaration and type", name)
            );
            return;
        }
        let local: LocalId = semantic_add_local(
            model,
            name,
            declared_type,
            kind == statement_kind_mutable_let(),
            function,
            scope,
            statement,
            param_id(0)
        );
        semantic_set_local_initialized(model, local, initialized);
    } else if kind == statement_kind_assignment() {
        let name: std::string = ast_statement_name(ast, statement);
        let local: LocalId = semantic_find_local(
            ast,
            model,
            name,
            function,
            scope
        );
        if local_id_is_none(local) {
            semantic_record_error(model, io::format("unknown local '{}'", name));
            return;
        }
        if !semantic_local_is_mutable(model, local) {
            semantic_record_error(
                model,
                io::format("cannot assign to immutable local '{}'", name)
            );
            return;
        }
        let value_type: TypeId = semantic_expression_type(
            ast,
            model,
            ast_statement_expression(ast, statement),
            function,
            scope
        );
        if !semantic_has_error(model)
            && !semantic_expression_matches_type(
                ast,
                ast_statement_expression(ast, statement),
                value_type,
                semantic_local_type(model, local)
            )
        {
            semantic_record_error(
                model,
                io::format("assignment type mismatch for local '{}'", name)
            );
        }
        if !semantic_has_error(model) {
            semantic_set_local_initialized(model, local, true);
        }
    } else if kind == statement_kind_pointer_assignment() {
        semantic_check_pointer_assignment(
            ast,
            model,
            statement,
            function,
            scope
        );
    } else if kind == statement_kind_expression() {
        semantic_expression_type(
            ast,
            model,
            ast_statement_expression(ast, statement),
            function,
            scope
        );
    }
}

priv func semantic_check_pointer_assignment(
    ast: Ast,
    model: SemanticModel,
    statement: StmtId,
    function: FunctionId,
    scope: BlockId,
) {
    let target: ExprId = ast_statement_target(ast, statement);
    let target_type: TypeId = semantic_expression_type(
        ast,
        model,
        target,
        function,
        scope
    );
    if semantic_has_error(model) {
        return;
    }
    let value: ExprId = ast_statement_expression(ast, statement);
    let value_type: TypeId = semantic_expression_type(
        ast,
        model,
        value,
        function,
        scope
    );
    if !semantic_has_error(model)
        && !semantic_expression_matches_type(
            ast,
            value,
            value_type,
            target_type
        )
    {
        semantic_record_error(model, "pointer assignment type mismatch");
    }
}

priv func local_id_is_none(local: LocalId) -> bool {
    return local.value == 0;
}

pub func semantic_type_is(
    ast: Ast,
    type_id: TypeId,
    expected: std::string,
) -> bool {
    return !type_id_is_none(type_id)
        && llvm_token_is(ast_type_name(ast, type_id), expected);
}

priv func semantic_is_integer_type(ast: Ast, type_id: TypeId) -> bool {
    return semantic_type_is(ast, type_id, "i32")
        || semantic_type_is(ast, type_id, "i64")
        || semantic_type_is(ast, type_id, "u32")
        || semantic_type_is(ast, type_id, "u8")
        || semantic_type_is(ast, type_id, "usize")
        || semantic_type_is(ast, type_id, "isize");
}

priv func semantic_is_signed_integer_type(ast: Ast, type_id: TypeId) -> bool {
    return semantic_type_is(ast, type_id, "i32")
        || semantic_type_is(ast, type_id, "i64")
        || semantic_type_is(ast, type_id, "isize");
}

priv func semantic_is_pointer_index_type(
    ast: Ast,
    type_id: TypeId,
) -> bool {
    return semantic_type_is(ast, type_id, "i32")
        || semantic_type_is(ast, type_id, "i64")
        || semantic_type_is(ast, type_id, "u32")
        || semantic_type_is(ast, type_id, "usize")
        || semantic_type_is(ast, type_id, "isize");
}

pub func semantic_type_is_unsigned_integer(
    ast: Ast,
    type_id: TypeId,
) -> bool {
    return semantic_type_is(ast, type_id, "u32")
        || semantic_type_is(ast, type_id, "u8")
        || semantic_type_is(ast, type_id, "usize");
}

priv func semantic_expression_is_integer_literal(
    ast: Ast,
    expression: ExprId,
) -> bool {
    return !expr_id_is_none(expression)
        && ast_expression_kind(ast, expression) == expr_kind_integer();
}

priv func semantic_expression_matches_type(
    ast: Ast,
    expression: ExprId,
    actual_type: TypeId,
    expected_type: TypeId,
) -> bool {
    if type_id_equal(actual_type, expected_type) {
        return true;
    }
    return semantic_expression_is_integer_literal(ast, expression)
        && semantic_is_integer_type(ast, expected_type);
}

priv func semantic_binary_operand_type(
    ast: Ast,
    left_expression: ExprId,
    left_type: TypeId,
    right_expression: ExprId,
    right_type: TypeId,
) -> TypeId {
    if type_id_equal(left_type, right_type) {
        return left_type;
    }
    if semantic_expression_is_integer_literal(ast, left_expression)
        && semantic_is_integer_type(ast, right_type)
    {
        return right_type;
    }
    if semantic_expression_is_integer_literal(ast, right_expression)
        && semantic_is_integer_type(ast, left_type)
    {
        return left_type;
    }
    return ast_no_type();
}

priv func semantic_add_local(
    model: SemanticModel,
    name: std::string,
    type_id: TypeId,
    mutable: bool,
    function: FunctionId,
    block: BlockId,
    statement: StmtId,
    parameter: ParamId,
) -> LocalId {
    let local: LocalId = local_id(model.local_names.len());
    model.local_names.push(name);
    model.local_types.push(type_id.value);
    mut mutable_flag: usize = 0;
    if mutable {
        mutable_flag = 1;
    }
    model.local_mutable.push(mutable_flag);
    model.local_initialized.push(1);
    model.local_functions.push(function.value);
    model.local_blocks.push(block.value);
    model.local_statements.push(statement.value);
    model.local_parameters.push(parameter.value);
    return local;
}

priv func semantic_local_in_block(
    model: SemanticModel,
    name: std::string,
    function: FunctionId,
    block: BlockId,
) -> LocalId {
    mut index: usize = model.local_names.len();
    while index > 1 {
        index -= 1;
        if llvm_token_is(model.local_names.get(index), name)
            && model.local_functions.get(index) == function.value
            && model.local_blocks.get(index) == block.value
        {
            return local_id(index);
        }
    }
    return local_id(0);
}

pub func semantic_find_local(
    ast: Ast,
    model: SemanticModel,
    name: std::string,
    function: FunctionId,
    block: BlockId,
) -> LocalId {
    mut index: usize = model.local_names.len();
    while index > 1 {
        index -= 1;
        if llvm_token_is(model.local_names.get(index), name)
            && model.local_functions.get(index) == function.value
        {
            mut scope: BlockId = block;
            while !block_id_is_none(scope) {
                if model.local_blocks.get(index) == scope.value {
                    return local_id(index);
                }
                scope = ast_block_parent(ast, scope);
            }
        }
    }
    return local_id(0);
}

pub func semantic_local_for_statement(
    model: SemanticModel,
    statement: StmtId,
) -> LocalId {
    mut index: usize = 1;
    while index < model.local_statements.len() {
        if model.local_statements.get(index) == statement.value {
            return local_id(index);
        }
        index += 1;
    }
    return local_id(0);
}

pub func semantic_local_for_parameter(
    model: SemanticModel,
    parameter: ParamId,
) -> LocalId {
    mut index: usize = 1;
    while index < model.local_parameters.len() {
        if model.local_parameters.get(index) == parameter.value {
            return local_id(index);
        }
        index += 1;
    }
    return local_id(0);
}

pub func semantic_local_type(
    model: SemanticModel,
    local: LocalId,
) -> TypeId {
    return type_id(model.local_types.get(local.value));
}

pub func semantic_local_is_mutable(
    model: SemanticModel,
    local: LocalId,
) -> bool {
    return model.local_mutable.get(local.value) == 1;
}

priv func semantic_local_is_initialized(
    model: SemanticModel,
    local: LocalId,
) -> bool {
    return model.local_initialized.get(local.value) == 1;
}

priv func semantic_set_local_initialized(
    model: SemanticModel,
    local: LocalId,
    initialized: bool,
) {
    mut value: usize = 0;
    if initialized {
        value = 1;
    }
    model.local_initialized.set(local.value, value);
}

priv func semantic_snapshot_initialization(
    model: SemanticModel,
) -> List<usize> {
    mut snapshot: List<usize> = null;
    mut index: usize = 0;
    while index < model.local_initialized.len() {
        snapshot = snapshot.push(model.local_initialized.get(index));
        index += 1;
    }
    return snapshot;
}

priv func semantic_restore_initialization(
    model: SemanticModel,
    snapshot: List<usize>,
) {
    mut index: usize = 0;
    while index < snapshot.len() && index < model.local_initialized.len() {
        model.local_initialized.set(index, snapshot.get(index));
        index += 1;
    }
}

priv func semantic_intersect_initialization(
    model: SemanticModel,
    left: List<usize>,
    right: List<usize>,
    limit: usize,
) {
    mut index: usize = 0;
    while index < limit && index < left.len() && index < right.len() {
        mut initialized: usize = 0;
        if left.get(index) == 1 && right.get(index) == 1 {
            initialized = 1;
        }
        model.local_initialized.set(index, initialized);
        index += 1;
    }
}

pub func semantic_find_function(ast: Ast, name: std::string) -> FunctionId {
    mut function: FunctionId = ast_first_function(ast);
    while !function_id_is_none(function) {
        if llvm_token_is(ast_function_name(ast, function), name) {
            return function;
        }
        function = ast_next_function(ast, function);
    }
    return function_id(0);
}

pub func semantic_expression_type(
    ast: Ast,
    model: SemanticModel,
    expression: ExprId,
    function: FunctionId,
    block: BlockId,
) -> TypeId {
    let kind: ExprKind = ast_expression_kind(ast, expression);
    let i32_type: TypeId = ast_intern_type(ast, "i32");
    let bool_type: TypeId = ast_intern_type(ast, "bool");

    if kind == expr_kind_integer() {
        return i32_type;
    }
    if kind == expr_kind_boolean() {
        return bool_type;
    }
    if kind == expr_kind_name() {
        let local: LocalId = semantic_find_local(
            ast,
            model,
            ast_expression_text(ast, expression),
            function,
            block
        );
        if local_id_is_none(local) {
            semantic_record_error(
                model,
                io::format(
                    "unknown local '{}'",
                    ast_expression_text(ast, expression)
                )
            );
            return ast_no_type();
        }
        if !semantic_local_is_initialized(model, local) {
            semantic_record_error(
                model,
                io::format(
                    "variable '{}' is used before it is initialized",
                    ast_expression_text(ast, expression)
                )
            );
            return ast_no_type();
        }
        return semantic_local_type(model, local);
    }
    if kind == expr_kind_unary() {
        let operator: std::string = ast_expression_text(ast, expression);
        let operand_type: TypeId = semantic_expression_type(
            ast,
            model,
            ast_expression_left(ast, expression),
            function,
            block
        );
        if semantic_has_error(model) {
            return ast_no_type();
        }
        if llvm_token_is(operator, "!")
            && semantic_type_is(ast, operand_type, "bool")
        {
            return bool_type;
        }
        if llvm_token_is(operator, "*") {
            let pointer_name: std::string = ast_type_name(ast, operand_type);
            let pointer_length: usize = io::byte_length(pointer_name);
            if pointer_length > 1 && pointer_name[0] == b'*' {
                return ast_intern_type(
                    ast,
                    io::slice(pointer_name, 1, pointer_length - 1)
                );
            }
            semantic_record_error(
                model,
                "dereference requires a pointer operand"
            );
            return ast_no_type();
        }
        if (llvm_token_is(operator, "+") || llvm_token_is(operator, "-"))
            && semantic_is_signed_integer_type(ast, operand_type)
        {
            return operand_type;
        }
        if llvm_token_is(operator, "~")
            && semantic_is_integer_type(ast, operand_type)
        {
            return operand_type;
        }
        semantic_record_error(model, "invalid unary operand type");
        return ast_no_type();
    }
    if kind == expr_kind_binary() {
        let operator: std::string = ast_expression_text(ast, expression);
        let left_type: TypeId = semantic_expression_type(
            ast,
            model,
            ast_expression_left(ast, expression),
            function,
            block
        );
        let right_type: TypeId = semantic_expression_type(
            ast,
            model,
            ast_expression_right(ast, expression),
            function,
            block
        );
        if semantic_has_error(model) {
            return ast_no_type();
        }
        if llvm_token_is(operator, "[]") {
            let pointer_name: std::string = ast_type_name(ast, left_type);
            let pointer_length: usize = io::byte_length(pointer_name);
            if pointer_length > 1
                && pointer_name[0] == b'*'
                && semantic_is_pointer_index_type(ast, right_type)
            {
                return ast_intern_type(
                    ast,
                    io::slice(pointer_name, 1, pointer_length - 1)
                );
            }
            semantic_record_error(
                model,
                "indexing requires a pointer and an integer index"
            );
            return ast_no_type();
        }
        let operand_type: TypeId = semantic_binary_operand_type(
            ast,
            ast_expression_left(ast, expression),
            left_type,
            ast_expression_right(ast, expression),
            right_type
        );

        if llvm_token_is(operator, "&&") || llvm_token_is(operator, "||") {
            if semantic_type_is(ast, left_type, "bool")
                && semantic_type_is(ast, right_type, "bool")
            {
                return bool_type;
            }
        } else if llvm_token_is(operator, "==")
            || llvm_token_is(operator, "!=")
        {
            if !type_id_is_none(operand_type) {
                return bool_type;
            }
        } else if llvm_token_is(operator, "<")
            || llvm_token_is(operator, "<=")
            || llvm_token_is(operator, ">")
            || llvm_token_is(operator, ">=")
        {
            if semantic_is_integer_type(ast, operand_type)
            {
                return bool_type;
            }
        } else if (
            llvm_token_is(operator, "+")
            || llvm_token_is(operator, "-")
            || llvm_token_is(operator, "*")
            || llvm_token_is(operator, "/")
            || llvm_token_is(operator, "%")
            || llvm_token_is(operator, "&")
            || llvm_token_is(operator, "|")
            || llvm_token_is(operator, "^")
            || llvm_token_is(operator, "<<")
            || llvm_token_is(operator, ">>")
            || llvm_token_is(operator, ">>>")
        ) && semantic_is_integer_type(ast, operand_type)
        {
            return operand_type;
        }
        semantic_record_error(
            model,
            io::format("invalid operands for '{}'", operator)
        );
        return ast_no_type();
    }
    if kind == expr_kind_call() {
        let callee: FunctionId = semantic_find_function(
            ast,
            ast_expression_text(ast, expression)
        );
        if function_id_is_none(callee) {
            semantic_record_error(
                model,
                io::format(
                    "unknown function '{}'",
                    ast_expression_text(ast, expression)
                )
            );
            return ast_no_type();
        }

        mut parameter: ParamId = ast_first_parameter(ast, callee);
        mut argument: ExprId = ast_expression_first_argument(ast, expression);
        while !parameter_id_is_none(parameter)
            && !expr_id_is_none(argument)
        {
            let actual_type: TypeId = semantic_expression_type(
                ast,
                model,
                argument,
                function,
                block
            );
            if semantic_has_error(model) {
                return ast_no_type();
            }
            if !semantic_expression_matches_type(
                ast,
                argument,
                actual_type,
                ast_parameter_type(ast, parameter)
            ) {
                semantic_record_error(
                    model,
                    io::format(
                        "argument type mismatch in call to '{}'",
                        ast_function_name(ast, callee)
                    )
                );
                return ast_no_type();
            }
            parameter = ast_parameter_next(ast, parameter);
            argument = ast_expression_next_argument(ast, argument);
        }
        if !parameter_id_is_none(parameter) || !expr_id_is_none(argument) {
            semantic_record_error(
                model,
                io::format(
                    "argument count mismatch in call to '{}'",
                    ast_function_name(ast, callee)
                )
            );
            return ast_no_type();
        }
        return ast_function_return_type(ast, callee);
    }

    semantic_record_error(model, "unsupported expression");
    return ast_no_type();
}

priv func semantic_check_block(
    ast: Ast,
    model: SemanticModel,
    block: BlockId,
    function: FunctionId,
) {
    mut statement: StmtId = ast_first_statement(ast, block);
    while !statement_id_is_none(statement) && !semantic_has_error(model) {
        let kind: StatementKind = ast_statement_kind(ast, statement);
        if kind == statement_kind_let()
            || kind == statement_kind_mutable_let()
        {
            let name: std::string = ast_statement_name(ast, statement);
            if !local_id_is_none(
                semantic_local_in_block(model, name, function, block)
            ) {
                semantic_record_error(
                    model,
                    io::format("duplicate local '{}'", name)
                );
            } else {
                mut declared_type: TypeId = ast_statement_type(ast, statement);
                let expression: ExprId = ast_statement_expression(ast, statement);
                let initialized: bool = !expr_id_is_none(expression);
                if initialized {
                    let value_type: TypeId = semantic_expression_type(
                        ast,
                        model,
                        expression,
                        function,
                        block
                    );
                    if !semantic_has_error(model) {
                        if type_id_is_none(declared_type) {
                            declared_type = value_type;
                        } else if !semantic_expression_matches_type(
                            ast,
                            expression,
                            value_type,
                            declared_type
                        ) {
                            semantic_record_error(
                                model,
                                io::format(
                                    "initializer type mismatch for local '{}'",
                                    name
                                )
                            );
                        }
                    }
                } else if type_id_is_none(declared_type)
                    || kind != statement_kind_mutable_let()
                {
                    semantic_record_error(
                        model,
                        io::format(
                            "local '{}' requires a mutable declaration and type",
                            name
                        )
                    );
                }
                if !semantic_has_error(model) {
                    let local: LocalId = semantic_add_local(
                        model,
                        name,
                        declared_type,
                        kind == statement_kind_mutable_let(),
                        function,
                        block,
                        statement,
                        param_id(0)
                    );
                    semantic_set_local_initialized(model, local, initialized);
                }
            }
        } else if kind == statement_kind_assignment() {
            let name: std::string = ast_statement_name(ast, statement);
            let local: LocalId = semantic_find_local(
                ast,
                model,
                name,
                function,
                block
            );
            if local_id_is_none(local) {
                semantic_record_error(
                    model,
                    io::format("unknown local '{}'", name)
                );
            } else if !semantic_local_is_mutable(model, local) {
                semantic_record_error(
                    model,
                    io::format("cannot assign to immutable local '{}'", name)
                );
            } else {
                let value_type: TypeId = semantic_expression_type(
                    ast,
                    model,
                    ast_statement_expression(ast, statement),
                    function,
                    block
                );
                if !semantic_has_error(model)
                    && !semantic_expression_matches_type(
                        ast,
                        ast_statement_expression(ast, statement),
                        value_type,
                        semantic_local_type(model, local)
                    )
                {
                    semantic_record_error(
                        model,
                        io::format("assignment type mismatch for local '{}'", name)
                    );
                }
                if !semantic_has_error(model) {
                    semantic_set_local_initialized(model, local, true);
                }
            }
        } else if kind == statement_kind_pointer_assignment() {
            semantic_check_pointer_assignment(
                ast,
                model,
                statement,
                function,
                block
            );
        } else if kind == statement_kind_return() {
            let expression: ExprId = ast_statement_expression(ast, statement);
            let return_type: TypeId = ast_function_return_type(ast, function);
            if semantic_type_is(ast, return_type, "void") {
                if !expr_id_is_none(expression) {
                    semantic_record_error(
                        model,
                        "void function cannot return a value"
                    );
                }
            } else if expr_id_is_none(expression) {
                semantic_record_error(
                    model,
                    "non-void function must return a value"
                );
            } else {
                let actual_type: TypeId = semantic_expression_type(
                    ast,
                    model,
                    expression,
                    function,
                    block
                );
                if !semantic_has_error(model)
                    && !semantic_expression_matches_type(
                        ast,
                        expression,
                        actual_type,
                        return_type
                    )
                {
                    semantic_record_error(model, "return type mismatch");
                }
            }
        } else if kind == statement_kind_if() {
            let condition_type: TypeId = semantic_expression_type(
                ast,
                model,
                ast_statement_expression(ast, statement),
                function,
                block
            );
            if !semantic_has_error(model)
                && !semantic_type_is(ast, condition_type, "bool")
            {
                semantic_record_error(model, "if condition must be bool");
            }
            if !semantic_has_error(model) {
                let before: List<usize> = semantic_snapshot_initialization(model);
                semantic_check_block(
                    ast,
                    model,
                    ast_statement_body(ast, statement),
                    function
                );
                let after_then: List<usize> = semantic_snapshot_initialization(model);
                semantic_restore_initialization(model, before);
                mut after_else: List<usize> = before;
                let else_body: BlockId = ast_statement_else_body(ast, statement);
                let then_returns: bool = semantic_block_returns(
                    ast,
                    ast_statement_body(ast, statement)
                );
                let else_returns: bool = !block_id_is_none(else_body)
                    && semantic_block_returns(ast, else_body);
                if !semantic_has_error(model) && !block_id_is_none(else_body) {
                    semantic_check_block(ast, model, else_body, function);
                    after_else = semantic_snapshot_initialization(model);
                }
                if !semantic_has_error(model) {
                    if then_returns && else_returns {
                        semantic_restore_initialization(model, before);
                    } else if then_returns {
                        semantic_restore_initialization(model, after_else);
                    } else if else_returns {
                        semantic_restore_initialization(model, after_then);
                    } else {
                        semantic_intersect_initialization(
                            model,
                            after_then,
                            after_else,
                            before.len()
                        );
                    }
                }
            }
        } else if kind == statement_kind_while() {
            let condition_type: TypeId = semantic_expression_type(
                ast,
                model,
                ast_statement_expression(ast, statement),
                function,
                block
            );
            if !semantic_has_error(model)
                && !semantic_type_is(ast, condition_type, "bool")
            {
                semantic_record_error(model, "while condition must be bool");
            }
            if !semantic_has_error(model) {
                let before: List<usize> = semantic_snapshot_initialization(model);
                semantic_push_loop(
                    model,
                    ast_statement_label(ast, statement)
                );
                semantic_check_block(
                    ast,
                    model,
                    ast_statement_body(ast, statement),
                    function
                );
                semantic_pop_loop(model);
                semantic_restore_initialization(model, before);
            }
        } else if kind == statement_kind_for() {
            let body: BlockId = ast_statement_body(ast, statement);
            let scope: BlockId = ast_block_parent(ast, body);
            semantic_check_for_clause(
                ast,
                model,
                ast_statement_for_initializer(ast, statement),
                function,
                scope
            );
            let condition: ExprId = ast_statement_expression(ast, statement);
            if !semantic_has_error(model) && !expr_id_is_none(condition) {
                let condition_type: TypeId = semantic_expression_type(
                    ast,
                    model,
                    condition,
                    function,
                    scope
                );
                if !semantic_has_error(model)
                    && !semantic_type_is(ast, condition_type, "bool")
                {
                    semantic_record_error(model, "for condition must be bool");
                }
            }
            let before_body: List<usize> = semantic_snapshot_initialization(model);
            if !semantic_has_error(model) {
                semantic_push_loop(
                    model,
                    ast_statement_label(ast, statement)
                );
                semantic_check_block(ast, model, body, function);
                semantic_pop_loop(model);
            }
            if !semantic_has_error(model) {
                semantic_check_for_clause(
                    ast,
                    model,
                    ast_statement_for_step(ast, statement),
                    function,
                    scope
                );
            }
            semantic_restore_initialization(model, before_body);
        } else if kind == statement_kind_loop() {
            let before: List<usize> = semantic_snapshot_initialization(model);
            semantic_push_loop(
                model,
                ast_statement_label(ast, statement)
            );
            semantic_check_block(
                ast,
                model,
                ast_statement_body(ast, statement),
                function
            );
            semantic_pop_loop(model);
            semantic_restore_initialization(model, before);
        } else if kind == statement_kind_do_while() {
            let before: List<usize> = semantic_snapshot_initialization(model);
            semantic_push_loop(
                model,
                ast_statement_label(ast, statement)
            );
            semantic_check_block(
                ast,
                model,
                ast_statement_body(ast, statement),
                function
            );
            semantic_pop_loop(model);
            semantic_restore_initialization(model, before);
            if !semantic_has_error(model) {
                let condition_type: TypeId = semantic_expression_type(
                    ast,
                    model,
                    ast_statement_expression(ast, statement),
                    function,
                    block
                );
                if !semantic_has_error(model)
                    && !semantic_type_is(ast, condition_type, "bool")
                {
                    semantic_record_error(model, "do-while condition must be bool");
                }
            }
        } else if kind == statement_kind_break() {
            semantic_check_loop_control(
                model,
                ast_statement_label(ast, statement),
                "break"
            );
        } else if kind == statement_kind_continue() {
            semantic_check_loop_control(
                model,
                ast_statement_label(ast, statement),
                "continue"
            );
        } else if kind == statement_kind_block() {
            semantic_check_block(
                ast,
                model,
                ast_statement_body(ast, statement),
                function
            );
        } else if kind == statement_kind_expression() {
            semantic_expression_type(
                ast,
                model,
                ast_statement_expression(ast, statement),
                function,
                block
            );
        }
        statement = ast_statement_next(ast, statement);
    }
}

pub func semantic_block_returns(ast: Ast, block: BlockId) -> bool {
    mut statement: StmtId = ast_first_statement(ast, block);
    while !statement_id_is_none(statement) {
        let kind: StatementKind = ast_statement_kind(ast, statement);
        if kind == statement_kind_return() {
            return true;
        }
        if kind == statement_kind_block()
            && semantic_block_returns(
                ast,
                ast_statement_body(ast, statement)
            )
        {
            return true;
        }
        if kind == statement_kind_if() {
            let else_body: BlockId = ast_statement_else_body(ast, statement);
            if !block_id_is_none(else_body)
                && semantic_block_returns(
                    ast,
                    ast_statement_body(ast, statement)
                )
                && semantic_block_returns(ast, else_body)
            {
                return true;
            }
        }
        let condition: ExprId = ast_statement_expression(ast, statement);
        let condition_is_true: bool = !expr_id_is_none(condition)
            && ast_expression_kind(ast, condition) == expr_kind_boolean()
            && llvm_token_is(ast_expression_text(ast, condition), "true");
        let unconditional_loop: bool = kind == statement_kind_loop()
            || (
                kind == statement_kind_for()
                && expr_id_is_none(condition)
            )
            || (
                (
                    kind == statement_kind_while()
                    || kind == statement_kind_for()
                    || kind == statement_kind_do_while()
                )
                && condition_is_true
            );
        if kind == statement_kind_do_while()
            && semantic_block_returns(
                ast,
                ast_statement_body(ast, statement)
            )
        {
            return true;
        }
        if unconditional_loop {
            mut nested_labels: List<std::string> = null;
            mut nested_depth: List<usize> = null;
            nested_labels = nested_labels.push("");
            nested_depth = nested_depth.push(0);
            if !semantic_block_has_target_break(
                ast,
                ast_statement_body(ast, statement),
                ast_statement_label(ast, statement),
                nested_labels,
                nested_depth
            ) {
                return true;
            }
        }
        statement = ast_statement_next(ast, statement);
    }
    return false;
}

priv func semantic_break_targets_loop(
    ast: Ast,
    statement: StmtId,
    target_label: std::string,
    nested_labels: List<std::string>,
    nested_depth: List<usize>,
) -> bool {
    let label: std::string = ast_statement_label(ast, statement);
    if label == "" {
        return nested_depth.get(0) == 0;
    }

    mut index: usize = nested_depth.get(0);
    mut shadowed: bool = false;
    while index > 0 {
        if llvm_token_is(nested_labels.get(index), label) {
            shadowed = true;
        }
        index -= 1;
    }
    return !shadowed
        && target_label != ""
        && llvm_token_is(target_label, label);
}

priv func semantic_block_has_target_break(
    ast: Ast,
    block: BlockId,
    target_label: std::string,
    nested_labels: List<std::string>,
    nested_depth: List<usize>,
) -> bool {
    mut statement: StmtId = ast_first_statement(ast, block);
    while !statement_id_is_none(statement) {
        let kind: StatementKind = ast_statement_kind(ast, statement);
        if kind == statement_kind_break()
            && semantic_break_targets_loop(
                ast,
                statement,
                target_label,
                nested_labels,
                nested_depth
            )
        {
            return true;
        }
        if kind == statement_kind_while()
            || kind == statement_kind_for()
            || kind == statement_kind_loop()
            || kind == statement_kind_do_while()
        {
            let depth: usize = nested_depth.get(0) + 1;
            nested_depth.set(0, depth);
            while nested_labels.len() <= depth {
                nested_labels.push("");
            }
            nested_labels.set(depth, ast_statement_label(ast, statement));
            let has_break: bool = semantic_block_has_target_break(
                ast,
                ast_statement_body(ast, statement),
                target_label,
                nested_labels,
                nested_depth
            );
            nested_depth.set(0, depth - 1);
            if has_break {
                return true;
            }
        } else if kind == statement_kind_block()
            && semantic_block_has_target_break(
                ast,
                ast_statement_body(ast, statement),
                target_label,
                nested_labels,
                nested_depth
            )
        {
            return true;
        }
        if kind == statement_kind_if()
            && (
                semantic_block_has_target_break(
                    ast,
                    ast_statement_body(ast, statement),
                    target_label,
                    nested_labels,
                    nested_depth
                )
                || (
                    !block_id_is_none(
                        ast_statement_else_body(ast, statement)
                    )
                    && semantic_block_has_target_break(
                        ast,
                        ast_statement_else_body(ast, statement),
                        target_label,
                        nested_labels,
                        nested_depth
                    )
                )
            )
        {
            return true;
        }
        statement = ast_statement_next(ast, statement);
    }
    return false;
}

pub func semantic_analyze(ast: Ast) -> SemanticModel {
    mut model: SemanticModel = semantic_new();
    let main_function: FunctionId = semantic_find_function(ast, "main");
    if function_id_is_none(main_function) {
        semantic_record_error(model, "program must define main");
        return model;
    }
    if !semantic_type_is(
        ast,
        ast_function_return_type(ast, main_function),
        "i32"
    ) || !parameter_id_is_none(ast_first_parameter(ast, main_function))
    {
        semantic_record_error(model, "main must have signature func main() -> i32");
        return model;
    }

    mut function: FunctionId = ast_first_function(ast);
    while !function_id_is_none(function) && !semantic_has_error(model) {
        mut other: FunctionId = ast_next_function(ast, function);
        while !function_id_is_none(other) {
            if llvm_token_is(
                ast_function_name(ast, function),
                ast_function_name(ast, other)
            ) {
                semantic_record_error(
                    model,
                    io::format(
                        "duplicate function '{}'",
                        ast_function_name(ast, function)
                    )
                );
            }
            other = ast_next_function(ast, other);
        }

        let body: BlockId = ast_function_body(ast, function);
        mut parameter: ParamId = ast_first_parameter(ast, function);
        while !parameter_id_is_none(parameter) && !semantic_has_error(model) {
            let name: std::string = ast_parameter_name(ast, parameter);
            if !local_id_is_none(
                semantic_local_in_block(model, name, function, body)
            ) {
                semantic_record_error(
                    model,
                    io::format("duplicate parameter '{}'", name)
                );
            } else {
                semantic_add_local(
                    model,
                    name,
                    ast_parameter_type(ast, parameter),
                    false,
                    function,
                    body,
                    stmt_id(0),
                    parameter
                );
            }
            parameter = ast_parameter_next(ast, parameter);
        }
        if !semantic_has_error(model) {
            semantic_check_block(ast, model, body, function);
        }
        if !semantic_has_error(model)
            && !semantic_type_is(
                ast,
                ast_function_return_type(ast, function),
                "void"
            )
            && !semantic_block_returns(ast, body)
        {
            semantic_record_error(
                model,
                io::format(
                    "function '{}' may not return a value",
                    ast_function_name(ast, function)
                )
            );
        }
        function = ast_next_function(ast, function);
    }
    return model;
}

pub func semantic_error_message(model: SemanticModel) -> std::string {
    if !semantic_has_error(model) {
        return "";
    }
    return model.errors.get(1);
}

