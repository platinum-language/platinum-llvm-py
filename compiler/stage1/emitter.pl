import std::io as io;
from std::collections import List;
from stage1::ast import ExprKind, StatementKind, ExprId, StmtId, BlockId, FunctionId, ParamId, TypeId;
from stage1::ast import LocalId, Ast, expr_id_is_none, statement_id_is_none, block_id_is_none, function_id_is_none, parameter_id_is_none, ast_expression_kind;
from stage1::ast import ast_expression_text, ast_expression_left, ast_expression_right, ast_expression_first_argument, ast_expression_next_argument, ast_first_statement, ast_block_parent, ast_statement_kind, ast_statement_name;
from stage1::ast import ast_statement_expression, ast_statement_target, ast_statement_body, ast_statement_else_body, ast_statement_for_initializer, ast_statement_for_step, ast_statement_label, ast_statement_next, ast_first_parameter, ast_parameter_type, ast_parameter_next, ast_first_function;
from stage1::ast import ast_next_function, ast_function_name, ast_function_return_type, ast_function_body, ast_type_name, llvm_token_is;
from stage1::semantic import SemanticModel, semantic_type_is, semantic_type_is_unsigned_integer, semantic_find_local, semantic_local_for_statement, semantic_local_for_parameter, semantic_local_type, semantic_local_is_mutable, semantic_find_function;
from stage1::semantic import semantic_expression_type, semantic_block_returns;
from stage1::ast import expr_kind_integer, expr_kind_boolean, expr_kind_name, expr_kind_call, expr_kind_unary, expr_kind_binary;
from stage1::ast import statement_kind_let, statement_kind_mutable_let, statement_kind_assignment, statement_kind_pointer_assignment, statement_kind_return, statement_kind_if, statement_kind_while, statement_kind_for, statement_kind_loop, statement_kind_do_while, statement_kind_block, statement_kind_expression, statement_kind_break, statement_kind_continue;

macro emit_text($text:expr) {
    io::print($text);
}

class EmitterState {
    pub let local_values: List<std::string>;
    pub let value_counter: List<usize>;
    pub let label_counter: List<usize>;
    pub let terminated: List<usize>;
    pub let current_label: List<std::string>;
    pub let loop_break_targets: List<std::string>;
    pub let loop_continue_targets: List<std::string>;
    pub let loop_labels: List<std::string>;
    pub let loop_break_used: List<usize>;
    pub let loop_depth: List<usize>;
}

priv func emitter_new_state() -> EmitterState {
    mut local_values: List<std::string> = null;
    mut value_counter: List<usize> = null;
    mut label_counter: List<usize> = null;
    mut terminated: List<usize> = null;
    mut current_label: List<std::string> = null;
    mut loop_break_targets: List<std::string> = null;
    mut loop_continue_targets: List<std::string> = null;
    mut loop_labels: List<std::string> = null;
    mut loop_break_used: List<usize> = null;
    mut loop_depth: List<usize> = null;
    local_values = local_values.push("");
    value_counter = value_counter.push(0);
    label_counter = label_counter.push(0);
    terminated = terminated.push(0);
    current_label = current_label.push("entry");
    loop_break_targets = loop_break_targets.push("");
    loop_continue_targets = loop_continue_targets.push("");
    loop_labels = loop_labels.push("");
    loop_break_used = loop_break_used.push(0);
    loop_depth = loop_depth.push(0);
    return EmitterState(
        local_values,
        value_counter,
        label_counter,
        terminated,
        current_label,
        loop_break_targets,
        loop_continue_targets,
        loop_labels,
        loop_break_used,
        loop_depth
    );
}

priv func emitter_new_value(state: EmitterState) -> std::string {
    let value: usize = state.value_counter.get(0);
    state.value_counter.set(0, value + 1);
    return io::format("%v{}", value);
}

priv func emitter_new_label(
    state: EmitterState,
    prefix: std::string,
) -> std::string {
    let label: usize = state.label_counter.get(0);
    state.label_counter.set(0, label + 1);
    return io::format(io::format("{}.", prefix), label);
}

priv func emitter_mark_label(state: EmitterState, label: std::string) {
    io::println(io::format("{}:", label));
    state.current_label.set(0, label);
    state.terminated.set(0, 0);
}

priv func emitter_set_local(
    state: EmitterState,
    local: LocalId,
    value: std::string,
) {
    while state.local_values.len() <= local.value {
        state.local_values.push("");
    }
    state.local_values.set(local.value, value);
}

priv func emitter_get_local(
    state: EmitterState,
    local: LocalId,
) -> std::string {
    return state.local_values.get(local.value);
}

priv func emitter_read_local(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    local: LocalId,
) -> std::string {
    let value: std::string = emitter_get_local(state, local);
    if !semantic_local_is_mutable(model, local) {
        return value;
    }
    let llvm_type: std::string = emitter_llvm_type(
        ast,
        semantic_local_type(model, local)
    );
    let result: std::string = emitter_new_value(state);
    io::print(result);
    io::print(" = load ");
    io::print(llvm_type);
    io::print(", ");
    io::print(llvm_type);
    io::print("* ");
    io::println(value);
    return result;
}

priv func emitter_llvm_pointer_integer_type() -> std::string {
    let pointer_maximum: std::string = io::format(
        "{}",
        ~io::byte_length("")
    );
    if pointer_maximum == "4294967295" {
        return "i32";
    }
    return "i64";
}

priv func emitter_llvm_type(ast: Ast, type_id: TypeId) -> std::string {
    let type_name: std::string = ast_type_name(ast, type_id);
    if io::byte_length(type_name) > 0 && type_name[0] == b'*' {
        return "ptr";
    }
    if semantic_type_is(ast, type_id, "void") {
        return "void";
    }
    if semantic_type_is(ast, type_id, "bool") {
        return "i1";
    }
    if semantic_type_is(ast, type_id, "i64") {
        return "i64";
    }
    if semantic_type_is(ast, type_id, "u32") {
        return "i32";
    }
    if semantic_type_is(ast, type_id, "u8") {
        return "i8";
    }
    if semantic_type_is(ast, type_id, "usize")
        || semantic_type_is(ast, type_id, "isize")
    {
        return emitter_llvm_pointer_integer_type();
    }
    return "i32";
}

priv func emitter_function_symbol(
    ast: Ast,
    function: FunctionId,
) -> std::string {
    return io::format("@{}", ast_function_name(ast, function));
}

priv func emitter_call(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    expression: ExprId,
    function: FunctionId,
    block: BlockId,
) -> std::string {
    let callee: FunctionId = semantic_find_function(
        ast,
        ast_expression_text(ast, expression)
    );
    mut argument_values: List<std::string> = null;
    mut argument: ExprId = ast_expression_first_argument(ast, expression);
    while !expr_id_is_none(argument) {
        argument_values = argument_values.push(
            emitter_expression(ast, model, state, argument, function, block)
        );
        argument = ast_expression_next_argument(ast, argument);
    }

    let return_type: std::string = emitter_llvm_type(
        ast,
        ast_function_return_type(ast, callee)
    );
    mut result: std::string = "";
    if return_type != "void" {
        result = emitter_new_value(state);
        io::print(io::format("{} = ", result));
    }
    io::print("call ");
    io::print(return_type);
    io::print(" ");
    io::print(emitter_function_symbol(ast, callee));
    io::print("(");
    mut parameter: ParamId = ast_first_parameter(ast, callee);
    mut argument_index: usize = 0;
    while !parameter_id_is_none(parameter) {
        if argument_index > 0 {
            io::print(", ");
        }
        io::print(emitter_llvm_type(ast, ast_parameter_type(ast, parameter)));
        io::print(" ");
        io::print(argument_values.get(argument_index));
        argument_index += 1;
        parameter = ast_parameter_next(ast, parameter);
    }
    io::println(")");
    return result;
}

priv func emitter_logical_binary(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    expression: ExprId,
    function: FunctionId,
    block: BlockId,
) -> std::string {
    let operator: std::string = ast_expression_text(ast, expression);
    let left: std::string = emitter_expression(
        ast,
        model,
        state,
        ast_expression_left(ast, expression),
        function,
        block
    );
    let origin: std::string = state.current_label.get(0);
    let right_label: std::string = emitter_new_label(state, "logic.rhs");
    let end_label: std::string = emitter_new_label(state, "logic.end");
    io::print("br i1 ");
    io::print(left);
    io::print(", label %");
    if llvm_token_is(operator, "&&") {
        io::print(right_label);
        io::print(", label %");
        io::println(end_label);
    } else {
        io::print(end_label);
        io::print(", label %");
        io::println(right_label);
    }
    state.terminated.set(0, 1);

    emitter_mark_label(state, right_label);
    let right: std::string = emitter_expression(
        ast,
        model,
        state,
        ast_expression_right(ast, expression),
        function,
        block
    );
    let right_end: std::string = state.current_label.get(0);
    io::println(io::format("br label %{}", end_label));
    state.terminated.set(0, 1);

    emitter_mark_label(state, end_label);
    let result: std::string = emitter_new_value(state);
    mut short_value: std::string = "1";
    if llvm_token_is(operator, "&&") {
        short_value = "0";
    }
    io::print(io::format("{} = phi i1 [ ", result));
    io::print(short_value);
    io::print(", %");
    io::print(origin);
    io::print(" ], [ ");
    io::print(right);
    io::print(", %");
    io::print(right_end);
    io::println(" ]");
    return result;
}

priv func emitter_expression(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    expression: ExprId,
    function: FunctionId,
    block: BlockId,
) -> std::string {
    let kind: ExprKind = ast_expression_kind(ast, expression);
    let text: std::string = ast_expression_text(ast, expression);
    if kind == expr_kind_integer() {
        return text;
    }
    if kind == expr_kind_boolean() {
        if llvm_token_is(text, "true") {
            return "1";
        }
        return "0";
    }
    if kind == expr_kind_name() {
        let local: LocalId = semantic_find_local(
            ast,
            model,
            text,
            function,
            block
        );
        return emitter_read_local(ast, model, state, local);
    }
    if kind == expr_kind_call() {
        return emitter_call(ast, model, state, expression, function, block);
    }
    if kind == expr_kind_unary() {
        let operand_expression: ExprId = ast_expression_left(ast, expression);
        let operand_type: TypeId = semantic_expression_type(
            ast,
            model,
            operand_expression,
            function,
            block
        );
        let llvm_type: std::string = emitter_llvm_type(ast, operand_type);
        let operand: std::string = emitter_expression(
            ast,
            model,
            state,
            operand_expression,
            function,
            block
        );
        if llvm_token_is(text, "*") {
            let result_type: TypeId = semantic_expression_type(
                ast,
                model,
                expression,
                function,
                block
            );
            let result_llvm_type: std::string = emitter_llvm_type(
                ast,
                result_type
            );
            let result: std::string = emitter_new_value(state);
            io::print(io::format("{} = load ", result));
            io::print(result_llvm_type);
            io::print(", ptr ");
            io::println(operand);
            return result;
        }
        if llvm_token_is(text, "+") {
            return operand;
        }
        let result: std::string = emitter_new_value(state);
        if llvm_token_is(text, "!") {
            io::print(io::format("{} = xor i1 ", result));
            io::print(operand);
            io::println(", 1");
        } else if llvm_token_is(text, "~") {
            io::print(io::format("{} = xor ", result));
            io::print(llvm_type);
            io::print(" ");
            io::print(operand);
            io::println(", -1");
        } else {
            io::print(io::format("{} = sub ", result));
            io::print(llvm_type);
            io::print(" 0, ");
            io::println(operand);
        }
        return result;
    }
    if kind == expr_kind_binary() {
        if llvm_token_is(text, "[]") {
            let pointer_expression: ExprId = ast_expression_left(
                ast,
                expression
            );
            let index_expression: ExprId = ast_expression_right(
                ast,
                expression
            );
            let element_type: TypeId = semantic_expression_type(
                ast,
                model,
                expression,
                function,
                block
            );
            let element_llvm_type: std::string = emitter_llvm_type(
                ast,
                element_type
            );
            let index_type: TypeId = semantic_expression_type(
                ast,
                model,
                index_expression,
                function,
                block
            );
            let index_llvm_type: std::string = emitter_llvm_type(
                ast,
                index_type
            );
            let pointer: std::string = emitter_expression(
                ast,
                model,
                state,
                pointer_expression,
                function,
                block
            );
            let index: std::string = emitter_expression(
                ast,
                model,
                state,
                index_expression,
                function,
                block
            );
            let address: std::string = emitter_new_value(state);
            io::print(io::format("{} = getelementptr ", address));
            io::print(element_llvm_type);
            io::print(", ptr ");
            io::print(pointer);
            io::print(", ");
            io::print(index_llvm_type);
            io::print(" ");
            io::println(index);

            let value: std::string = emitter_new_value(state);
            io::print(io::format("{} = load ", value));
            io::print(element_llvm_type);
            io::print(", ptr ");
            io::println(address);
            return value;
        }
        if llvm_token_is(text, "&&") || llvm_token_is(text, "||") {
            return emitter_logical_binary(
                ast,
                model,
                state,
                expression,
                function,
                block
            );
        }
        let left_expression: ExprId = ast_expression_left(ast, expression);
        let left_type: TypeId = semantic_expression_type(
            ast,
            model,
            left_expression,
            function,
            block
        );
        let right_expression: ExprId = ast_expression_right(ast, expression);
        let right_type: TypeId = semantic_expression_type(
            ast,
            model,
            right_expression,
            function,
            block
        );
        mut operand_type: TypeId = left_type;
        if ast_expression_kind(ast, left_expression) == expr_kind_integer()
            && (
                semantic_type_is(ast, right_type, "i64")
                || semantic_type_is(ast, right_type, "u32")
                || semantic_type_is(ast, right_type, "u8")
                || semantic_type_is(ast, right_type, "usize")
                || semantic_type_is(ast, right_type, "isize")
            )
        {
            operand_type = right_type;
        }
        let llvm_type: std::string = emitter_llvm_type(ast, operand_type);
        let left: std::string = emitter_expression(
            ast,
            model,
            state,
            left_expression,
            function,
            block
        );
        let right: std::string = emitter_expression(
            ast,
            model,
            state,
            right_expression,
            function,
            block
        );
        let result: std::string = emitter_new_value(state);
        if llvm_token_is(text, "+") {
            io::print(io::format("{} = add ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "-") {
            io::print(io::format("{} = sub ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "*") {
            io::print(io::format("{} = mul ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "/") {
            if semantic_type_is_unsigned_integer(ast, operand_type) {
                io::print(io::format("{} = udiv ", result));
            } else {
                io::print(io::format("{} = sdiv ", result));
            }
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "%") {
            if semantic_type_is_unsigned_integer(ast, operand_type) {
                io::print(io::format("{} = urem ", result));
            } else {
                io::print(io::format("{} = srem ", result));
            }
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "&") {
            io::print(io::format("{} = and ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "|") {
            io::print(io::format("{} = or ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "^") {
            io::print(io::format("{} = xor ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "<<") {
            io::print(io::format("{} = shl ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, ">>") {
            if semantic_type_is_unsigned_integer(ast, operand_type) {
                io::print(io::format("{} = lshr ", result));
            } else {
                io::print(io::format("{} = ashr ", result));
            }
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, ">>>") {
            io::print(io::format("{} = lshr ", result));
            io::print(llvm_type);
            io::print(" ");
        } else if llvm_token_is(text, "==") || llvm_token_is(text, "!=") {
            mut predicate: std::string = "eq";
            if llvm_token_is(text, "!=") {
                predicate = "ne";
            }
            io::print(io::format("{} = icmp ", result));
            io::print(predicate);
            io::print(" ");
            io::print(llvm_type);
        } else {
            mut predicate: std::string = "slt";
            if semantic_type_is_unsigned_integer(ast, operand_type) {
                predicate = "ult";
            }
            if llvm_token_is(text, "<=") {
                predicate = "sle";
                if semantic_type_is_unsigned_integer(ast, operand_type) {
                    predicate = "ule";
                }
            } else if llvm_token_is(text, ">") {
                predicate = "sgt";
                if semantic_type_is_unsigned_integer(ast, operand_type) {
                    predicate = "ugt";
                }
            } else if llvm_token_is(text, ">=") {
                predicate = "sge";
                if semantic_type_is_unsigned_integer(ast, operand_type) {
                    predicate = "uge";
                }
            }
            io::print(io::format("{} = icmp ", result));
            io::print(predicate);
            io::print(" ");
            io::print(llvm_type);
            io::print(" ");
        }
        io::print(left);
        io::print(", ");
        io::println(right);
        return result;
    }
    return "";
}

priv func emitter_emit_if(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
    parent_block: BlockId,
) {
    let condition: std::string = emitter_expression(
        ast,
        model,
        state,
        ast_statement_expression(ast, statement),
        function,
        parent_block
    );
    let then_label: std::string = emitter_new_label(state, "if.then");
    let else_block: BlockId = ast_statement_else_body(ast, statement);
    let end_label: std::string = emitter_new_label(state, "if.end");
    mut else_label: std::string = "";
    io::print("br i1 ");
    io::print(condition);
    io::print(", label %");
    io::print(then_label);
    io::print(", label %");
    if block_id_is_none(else_block) {
        io::println(end_label);
    } else {
        else_label = emitter_new_label(state, "if.else");
        io::println(else_label);
    }
    state.terminated.set(0, 1);

    emitter_mark_label(state, then_label);
    let then_block: BlockId = ast_statement_body(ast, statement);
    emitter_emit_block(ast, model, state, then_block, function);
    let then_terminated: bool = state.terminated.get(0) == 1;

    if block_id_is_none(else_block) {
        if !then_terminated {
            io::println(io::format("br label %{}", end_label));
            state.terminated.set(0, 1);
        }
        emitter_mark_label(state, end_label);
        return;
    }

    if !then_terminated {
        io::println(io::format("br label %{}", end_label));
        state.terminated.set(0, 1);
    }
    emitter_mark_label(state, else_label);
    emitter_emit_block(ast, model, state, else_block, function);
    let else_terminated: bool = state.terminated.get(0) == 1;
    if !then_terminated || !else_terminated {
        if !else_terminated {
            io::println(io::format("br label %{}", end_label));
            state.terminated.set(0, 1);
        }
        emitter_mark_label(state, end_label);
    } else {
        state.terminated.set(0, 1);
    }
}

priv func emitter_push_loop(
    state: EmitterState,
    label: std::string,
    break_target: std::string,
    continue_target: std::string,
) {
    let depth: usize = state.loop_depth.get(0) + 1;
    state.loop_depth.set(0, depth);
    while state.loop_break_targets.len() <= depth {
        state.loop_break_targets.push("");
        state.loop_continue_targets.push("");
        state.loop_labels.push("");
        state.loop_break_used.push(0);
    }
    state.loop_labels.set(depth, label);
    state.loop_break_targets.set(depth, break_target);
    state.loop_continue_targets.set(depth, continue_target);
    state.loop_break_used.set(depth, 0);
}

priv func emitter_loop_target_index(
    state: EmitterState,
    label: std::string,
) -> usize {
    let depth: usize = state.loop_depth.get(0);
    if label == "" {
        return depth;
    }

    mut index: usize = depth;
    mut target: usize = 0;
    while index > 0 && target == 0 {
        if llvm_token_is(state.loop_labels.get(index), label) {
            target = index;
        } else {
            index -= 1;
        }
    }
    return target;
}

priv func emitter_pop_loop(state: EmitterState) {
    state.loop_depth.set(0, state.loop_depth.get(0) - 1);
}

priv func emitter_expression_is_true(ast: Ast, expression: ExprId) -> bool {
    return !expr_id_is_none(expression)
        && ast_expression_kind(ast, expression) == expr_kind_boolean()
        && llvm_token_is(ast_expression_text(ast, expression), "true");
}

priv func emitter_emit_while(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
    current_block: BlockId,
) {
    let condition_label: std::string = emitter_new_label(state, "while.cond");
    let body_label: std::string = emitter_new_label(state, "while.body");
    let end_label: std::string = emitter_new_label(state, "while.end");

    io::println(io::format("br label %{}", condition_label));
    state.terminated.set(0, 1);
    emitter_mark_label(state, condition_label);
    let condition_expression: ExprId = ast_statement_expression(
        ast,
        statement
    );
    let condition: std::string = emitter_expression(
        ast,
        model,
        state,
        condition_expression,
        function,
        current_block
    );
    if emitter_expression_is_true(ast, condition_expression) {
        io::println(io::format("br label %{}", body_label));
    } else {
        io::print("br i1 ");
        io::print(condition);
        io::print(", label %");
        io::print(body_label);
        io::print(", label %");
        io::println(end_label);
    }
    state.terminated.set(0, 1);

    emitter_push_loop(
        state,
        ast_statement_label(ast, statement),
        end_label,
        condition_label
    );
    let depth: usize = state.loop_depth.get(0);
    emitter_mark_label(state, body_label);
    emitter_emit_block(
        ast,
        model,
        state,
        ast_statement_body(ast, statement),
        function
    );
    if state.terminated.get(0) == 0 {
        io::println(io::format("br label %{}", condition_label));
        state.terminated.set(0, 1);
    }
    let has_break: bool = state.loop_break_used.get(depth) == 1;
    emitter_pop_loop(state);

    if !emitter_expression_is_true(ast, condition_expression) || has_break {
        emitter_mark_label(state, end_label);
    } else {
        state.terminated.set(0, 1);
    }
}

priv func emitter_emit_for(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
) {
    let body: BlockId = ast_statement_body(ast, statement);
    let scope: BlockId = ast_block_parent(ast, body);
    let initializer: StmtId = ast_statement_for_initializer(ast, statement);
    if !statement_id_is_none(initializer) {
        emitter_emit_statement(
            ast,
            model,
            state,
            initializer,
            function,
            scope
        );
    }

    let condition_label: std::string = emitter_new_label(state, "for.cond");
    let body_label: std::string = emitter_new_label(state, "for.body");
    let step_label: std::string = emitter_new_label(state, "for.step");
    let end_label: std::string = emitter_new_label(state, "for.end");
    io::println(io::format("br label %{}", condition_label));
    state.terminated.set(0, 1);
    emitter_mark_label(state, condition_label);

    let condition: ExprId = ast_statement_expression(ast, statement);
    let condition_is_true: bool = emitter_expression_is_true(ast, condition);
    if expr_id_is_none(condition) || condition_is_true {
        io::println(io::format("br label %{}", body_label));
    } else {
        let value: std::string = emitter_expression(
            ast,
            model,
            state,
            condition,
            function,
            scope
        );
        io::print("br i1 ");
        io::print(value);
        io::print(", label %");
        io::print(body_label);
        io::print(", label %");
        io::println(end_label);
    }
    state.terminated.set(0, 1);

    emitter_push_loop(
        state,
        ast_statement_label(ast, statement),
        end_label,
        step_label
    );
    let depth: usize = state.loop_depth.get(0);
    emitter_mark_label(state, body_label);
    emitter_emit_block(ast, model, state, body, function);
    if state.terminated.get(0) == 0 {
        io::println(io::format("br label %{}", step_label));
        state.terminated.set(0, 1);
    }

    emitter_mark_label(state, step_label);
    let step: StmtId = ast_statement_for_step(ast, statement);
    if !statement_id_is_none(step) {
        emitter_emit_statement(ast, model, state, step, function, scope);
    }
    io::println(io::format("br label %{}", condition_label));
    state.terminated.set(0, 1);
    emitter_pop_loop(state);

    if (!expr_id_is_none(condition) && !condition_is_true)
        || state.loop_break_used.get(depth) == 1
    {
        emitter_mark_label(state, end_label);
    } else {
        state.terminated.set(0, 1);
    }
}

priv func emitter_emit_loop(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
) {
    let body_label: std::string = emitter_new_label(state, "loop.body");
    let end_label: std::string = emitter_new_label(state, "loop.end");
    io::println(io::format("br label %{}", body_label));
    state.terminated.set(0, 1);

    emitter_push_loop(
        state,
        ast_statement_label(ast, statement),
        end_label,
        body_label
    );
    let depth: usize = state.loop_depth.get(0);
    emitter_mark_label(state, body_label);
    emitter_emit_block(
        ast,
        model,
        state,
        ast_statement_body(ast, statement),
        function
    );
    if state.terminated.get(0) == 0 {
        io::println(io::format("br label %{}", body_label));
        state.terminated.set(0, 1);
    }
    let has_break: bool = state.loop_break_used.get(depth) == 1;
    emitter_pop_loop(state);
    if has_break {
        emitter_mark_label(state, end_label);
    } else {
        state.terminated.set(0, 1);
    }
}

priv func emitter_emit_do_while(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
    current_block: BlockId,
) {
    let body_label: std::string = emitter_new_label(state, "do.body");
    let condition_label: std::string = emitter_new_label(state, "do.cond");
    let end_label: std::string = emitter_new_label(state, "do.end");
    io::println(io::format("br label %{}", body_label));
    state.terminated.set(0, 1);

    emitter_push_loop(
        state,
        ast_statement_label(ast, statement),
        end_label,
        condition_label
    );
    let depth: usize = state.loop_depth.get(0);
    emitter_mark_label(state, body_label);
    emitter_emit_block(
        ast,
        model,
        state,
        ast_statement_body(ast, statement),
        function
    );
    if semantic_block_returns(
        ast,
        ast_statement_body(ast, statement)
    ) {
        emitter_pop_loop(state);
        state.terminated.set(0, 1);
        return;
    }
    if state.terminated.get(0) == 0 {
        io::println(io::format("br label %{}", condition_label));
        state.terminated.set(0, 1);
    }

    emitter_mark_label(state, condition_label);
    let condition: std::string = emitter_expression(
        ast,
        model,
        state,
        ast_statement_expression(ast, statement),
        function,
        current_block
    );
    if emitter_expression_is_true(
        ast,
        ast_statement_expression(ast, statement)
    ) {
        io::println(io::format("br label %{}", body_label));
    } else {
        io::print("br i1 ");
        io::print(condition);
        io::print(", label %");
        io::print(body_label);
        io::print(", label %");
        io::println(end_label);
    }
    state.terminated.set(0, 1);
    let has_break: bool = state.loop_break_used.get(depth) == 1;
    emitter_pop_loop(state);
    if !emitter_expression_is_true(
        ast,
        ast_statement_expression(ast, statement)
    ) || has_break
    {
        emitter_mark_label(state, end_label);
    } else {
        state.terminated.set(0, 1);
    }
}

priv func emitter_emit_statement(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    statement: StmtId,
    function: FunctionId,
    current_block: BlockId,
) {
    let kind: StatementKind = ast_statement_kind(ast, statement);
    if kind == statement_kind_let()
        || kind == statement_kind_mutable_let()
    {
        let expression: ExprId = ast_statement_expression(ast, statement);
        let local: LocalId = semantic_local_for_statement(model, statement);
        if kind == statement_kind_mutable_let() {
            let llvm_type: std::string = emitter_llvm_type(
                ast,
                semantic_local_type(model, local)
            );
            let slot: std::string = emitter_new_value(state);
            io::print(slot);
            io::print(" = alloca ");
            io::println(llvm_type);
            emitter_set_local(state, local, slot);
            if !expr_id_is_none(expression) {
                let value: std::string = emitter_expression(
                    ast,
                    model,
                    state,
                    expression,
                    function,
                    current_block
                );
                io::print("store ");
                io::print(llvm_type);
                io::print(" ");
                io::print(value);
                io::print(", ");
                io::print(llvm_type);
                io::print("* ");
                io::println(slot);
            }
        } else {
            let value: std::string = emitter_expression(
                ast,
                model,
                state,
                expression,
                function,
                current_block
            );
            emitter_set_local(state, local, value);
        }
    } else if kind == statement_kind_assignment() {
        let local: LocalId = semantic_find_local(
            ast,
            model,
            ast_statement_name(ast, statement),
            function,
            current_block
        );
        let value: std::string = emitter_expression(
            ast,
            model,
            state,
            ast_statement_expression(ast, statement),
            function,
            current_block
        );
        let llvm_type: std::string = emitter_llvm_type(
            ast,
            semantic_local_type(model, local)
        );
        let slot: std::string = emitter_get_local(state, local);
        io::print("store ");
        io::print(llvm_type);
        io::print(" ");
        io::print(value);
        io::print(", ");
        io::print(llvm_type);
        io::print("* ");
        io::println(slot);
    } else if kind == statement_kind_pointer_assignment() {
        let target: ExprId = ast_statement_target(ast, statement);
        let target_kind: ExprKind = ast_expression_kind(ast, target);
        let target_type: TypeId = semantic_expression_type(
            ast,
            model,
            target,
            function,
            current_block
        );
        let llvm_type: std::string = emitter_llvm_type(ast, target_type);
        mut address: std::string = "";
        if target_kind == expr_kind_unary() {
            address = emitter_expression(
                ast,
                model,
                state,
                ast_expression_left(ast, target),
                function,
                current_block
            );
        } else {
            let pointer_expression: ExprId = ast_expression_left(ast, target);
            let index_expression: ExprId = ast_expression_right(ast, target);
            let index_type: TypeId = semantic_expression_type(
                ast,
                model,
                index_expression,
                function,
                current_block
            );
            let index_llvm_type: std::string = emitter_llvm_type(
                ast,
                index_type
            );
            let pointer: std::string = emitter_expression(
                ast,
                model,
                state,
                pointer_expression,
                function,
                current_block
            );
            let index: std::string = emitter_expression(
                ast,
                model,
                state,
                index_expression,
                function,
                current_block
            );
            address = emitter_new_value(state);
            io::print(io::format("{} = getelementptr ", address));
            io::print(llvm_type);
            io::print(", ptr ");
            io::print(pointer);
            io::print(", ");
            io::print(index_llvm_type);
            io::print(" ");
            io::println(index);
        }
        let value: std::string = emitter_expression(
            ast,
            model,
            state,
            ast_statement_expression(ast, statement),
            function,
            current_block
        );
        io::print("store ");
        io::print(llvm_type);
        io::print(" ");
        io::print(value);
        io::print(", ptr ");
        io::println(address);
    } else if kind == statement_kind_return() {
        let expression: ExprId = ast_statement_expression(ast, statement);
        if expr_id_is_none(expression) {
            io::println("ret void");
        } else {
            let value: std::string = emitter_expression(
                ast,
                model,
                state,
                expression,
                function,
                current_block
            );
            io::print("ret ");
            io::print(
                emitter_llvm_type(
                    ast,
                    ast_function_return_type(ast, function)
                )
            );
            io::print(" ");
            io::println(value);
        }
        state.terminated.set(0, 1);
    } else if kind == statement_kind_if() {
        emitter_emit_if(ast, model, state, statement, function, current_block);
    } else if kind == statement_kind_while() {
        emitter_emit_while(
            ast,
            model,
            state,
            statement,
            function,
            current_block
        );
    } else if kind == statement_kind_for() {
        emitter_emit_for(ast, model, state, statement, function);
    } else if kind == statement_kind_loop() {
        emitter_emit_loop(ast, model, state, statement, function);
    } else if kind == statement_kind_do_while() {
        emitter_emit_do_while(
            ast,
            model,
            state,
            statement,
            function,
            current_block
        );
    } else if kind == statement_kind_break() {
        let depth: usize = emitter_loop_target_index(
            state,
            ast_statement_label(ast, statement)
        );
        state.loop_break_used.set(depth, 1);
        io::println(
            io::format(
                "br label %{}",
                state.loop_break_targets.get(depth)
            )
        );
        state.terminated.set(0, 1);
    } else if kind == statement_kind_continue() {
        let depth: usize = emitter_loop_target_index(
            state,
            ast_statement_label(ast, statement)
        );
        io::println(
            io::format(
                "br label %{}",
                state.loop_continue_targets.get(depth)
            )
        );
        state.terminated.set(0, 1);
    } else if kind == statement_kind_block() {
        emitter_emit_block(
            ast,
            model,
            state,
            ast_statement_body(ast, statement),
            function
        );
    } else if kind == statement_kind_expression() {
        emitter_expression(
            ast,
            model,
            state,
            ast_statement_expression(ast, statement),
            function,
            current_block
        );
    }
}

priv func emitter_emit_block(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    block: BlockId,
    function: FunctionId,
) {
    mut statement: StmtId = ast_first_statement(ast, block);
    while !statement_id_is_none(statement) && state.terminated.get(0) == 0 {
        emitter_emit_statement(ast, model, state, statement, function, block);
        statement = ast_statement_next(ast, statement);
    }
}

priv func emitter_emit_function(
    ast: Ast,
    model: SemanticModel,
    state: EmitterState,
    function: FunctionId,
) {
    $emit_text("define ");
    io::print(emitter_llvm_type(ast, ast_function_return_type(ast, function)));
    io::print(" ");
    io::print(emitter_function_symbol(ast, function));
    io::print("(");
    mut parameter: ParamId = ast_first_parameter(ast, function);
    mut parameter_index: usize = 0;
    while !parameter_id_is_none(parameter) {
        if parameter_index > 0 {
            io::print(", ");
        }
        io::print(emitter_llvm_type(ast, ast_parameter_type(ast, parameter)));
        io::print(" ");
        io::print(io::format("%arg{}", parameter_index));
        parameter_index += 1;
        parameter = ast_parameter_next(ast, parameter);
    }
    io::println(") {");
    io::println("entry:");

    state.terminated.set(0, 0);
    state.current_label.set(0, "entry");
    parameter = ast_first_parameter(ast, function);
    parameter_index = 0;
    while !parameter_id_is_none(parameter) {
        emitter_set_local(
            state,
            semantic_local_for_parameter(model, parameter),
            io::format("%arg{}", parameter_index)
        );
        parameter_index += 1;
        parameter = ast_parameter_next(ast, parameter);
    }

    emitter_emit_block(
        ast,
        model,
        state,
        ast_function_body(ast, function),
        function
    );
    if state.terminated.get(0) == 0
        && semantic_type_is(
            ast,
            ast_function_return_type(ast, function),
            "void"
        )
    {
        io::println("ret void");
        state.terminated.set(0, 1);
    }
    io::println("}");
    io::println("");
}

pub func emitter_emit_program(ast: Ast, model: SemanticModel) {
    let state: EmitterState = emitter_new_state();
    mut function: FunctionId = ast_first_function(ast);
    while !function_id_is_none(function) {
        emitter_emit_function(ast, model, state, function);
        function = ast_next_function(ast, function);
    }
}

