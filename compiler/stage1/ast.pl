import std::io as io;
from std::collections import List;

pub enum ExprKind {
    Invalid,
    Integer,
    Boolean,
    Name,
    Call,
    Unary,
    Binary,
}

pub enum StatementKind {
    Invalid,
    Let,
    MutableLet,
    Assignment,
    PointerAssignment,
    Return,
    If,
    While,
    For,
    Loop,
    DoWhile,
    Block,
    Expression,
    Break,
    Continue,
}

pub func expr_kind_integer() -> ExprKind {
    return ExprKind::Integer;
}

pub func expr_kind_invalid() -> ExprKind {
    return ExprKind::Invalid;
}

pub func expr_kind_boolean() -> ExprKind {
    return ExprKind::Boolean;
}

pub func expr_kind_name() -> ExprKind {
    return ExprKind::Name;
}

pub func expr_kind_call() -> ExprKind {
    return ExprKind::Call;
}

pub func expr_kind_unary() -> ExprKind {
    return ExprKind::Unary;
}

pub func expr_kind_binary() -> ExprKind {
    return ExprKind::Binary;
}

pub func statement_kind_let() -> StatementKind {
    return StatementKind::Let;
}

pub func statement_kind_invalid() -> StatementKind {
    return StatementKind::Invalid;
}

pub func statement_kind_mutable_let() -> StatementKind {
    return StatementKind::MutableLet;
}

pub func statement_kind_assignment() -> StatementKind {
    return StatementKind::Assignment;
}

pub func statement_kind_pointer_assignment() -> StatementKind {
    return StatementKind::PointerAssignment;
}

pub func statement_kind_return() -> StatementKind {
    return StatementKind::Return;
}

pub func statement_kind_if() -> StatementKind {
    return StatementKind::If;
}

pub func statement_kind_while() -> StatementKind {
    return StatementKind::While;
}

pub func statement_kind_for() -> StatementKind {
    return StatementKind::For;
}

pub func statement_kind_loop() -> StatementKind {
    return StatementKind::Loop;
}

pub func statement_kind_do_while() -> StatementKind {
    return StatementKind::DoWhile;
}

pub func statement_kind_block() -> StatementKind {
    return StatementKind::Block;
}

pub func statement_kind_expression() -> StatementKind {
    return StatementKind::Expression;
}

pub func statement_kind_break() -> StatementKind {
    return StatementKind::Break;
}

pub func statement_kind_continue() -> StatementKind {
    return StatementKind::Continue;
}

pub struct ExprId {
    value: usize,
}

pub struct StmtId {
    value: usize,
}

pub struct BlockId {
    value: usize,
}

pub struct FunctionId {
    value: usize,
}

pub struct ParamId {
    value: usize,
}

pub struct TypeId {
    value: usize,
}

pub struct LocalId {
    value: usize,
}

pub struct Ast {
    type_names: List<std::string>,

    expr_kinds: List<ExprKind>,
    expr_texts: List<std::string>,
    expr_left: List<usize>,
    expr_right: List<usize>,
    expr_first_argument: List<usize>,
    expr_next_argument: List<usize>,

    statement_kinds: List<StatementKind>,
    statement_names: List<std::string>,
    statement_types: List<usize>,
    statement_expressions: List<usize>,
    statement_targets: List<usize>,
    statement_bodies: List<usize>,
    statement_else_bodies: List<usize>,
    statement_for_initializers: List<usize>,
    statement_for_steps: List<usize>,
    statement_next: List<usize>,

    block_first_statement: List<usize>,
    block_last_statement: List<usize>,
    block_parent: List<usize>,

    function_names: List<std::string>,
    function_return_types: List<usize>,
    function_first_parameters: List<usize>,
    function_bodies: List<usize>,
    function_next: List<usize>,

    parameter_names: List<std::string>,
    parameter_types: List<usize>,
    parameter_next: List<usize>,

    parse_status: List<usize>,
}

pub func expr_id(value: usize) -> ExprId {
    return ExprId(value);
}

pub func stmt_id(value: usize) -> StmtId {
    return StmtId(value);
}

pub func block_id(value: usize) -> BlockId {
    return BlockId(value);
}

pub func function_id(value: usize) -> FunctionId {
    return FunctionId(value);
}

pub func param_id(value: usize) -> ParamId {
    return ParamId(value);
}

pub func type_id(value: usize) -> TypeId {
    return TypeId(value);
}

pub func local_id(value: usize) -> LocalId {
    return LocalId(value);
}

priv func new_index_table() -> List<usize> {
    mut values: List<usize> = null;
    return values.push(0);
}

priv func new_text_table() -> List<std::string> {
    mut values: List<std::string> = null;
    return values.push("");
}

priv func new_expression_kind_table() -> List<ExprKind> {
    mut values: List<ExprKind> = null;
    return values.push(ExprKind::Invalid);
}

priv func new_statement_kind_table() -> List<StatementKind> {
    mut values: List<StatementKind> = null;
    return values.push(StatementKind::Invalid);
}

pub func ast_new() -> Ast {
    mut parse_status: List<usize> = new_index_table();
    parse_status.set(0, 1);
    parse_status.push(0);
    return Ast(
        new_text_table(),
        new_expression_kind_table(),
        new_text_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_statement_kind_table(),
        new_text_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_text_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_index_table(),
        new_text_table(),
        new_index_table(),
        new_index_table(),
        parse_status
    );
}

pub func ast_parse_valid(ast: Ast) -> bool {
    return ast.parse_status.get(0) == 1;
}

pub func ast_parse_error_token(ast: Ast) -> usize {
    return ast.parse_status.get(1);
}

pub func ast_mark_parse_error(ast: Ast, token: usize) {
    ast.parse_status.set(0, 0);
    ast.parse_status.set(1, token);
}

pub func type_id_is_none(type_id: TypeId) -> bool {
    return type_id.value == 0;
}

pub func type_id_equal(left: TypeId, right: TypeId) -> bool {
    return left.value == right.value;
}

pub func ast_no_type() -> TypeId {
    return TypeId(0);
}

pub func expr_id_is_none(expression: ExprId) -> bool {
    return expression.value == 0;
}

pub func ast_no_expression() -> ExprId {
    return ExprId(0);
}

pub func statement_id_is_none(statement: StmtId) -> bool {
    return statement.value == 0;
}

pub func block_id_is_none(block: BlockId) -> bool {
    return block.value == 0;
}

pub func ast_no_block() -> BlockId {
    return BlockId(0);
}

pub func function_id_is_none(function: FunctionId) -> bool {
    return function.value == 0;
}

pub func parameter_id_is_none(parameter: ParamId) -> bool {
    return parameter.value == 0;
}

pub func ast_intern_type(ast: Ast, name: std::string) -> TypeId {
    mut index: usize = 1;
    while index < ast.type_names.len() {
        if llvm_token_is(ast.type_names.get(index), name) {
            return TypeId(index);
        }
        index += 1;
    }

    let type_id: TypeId = TypeId(ast.type_names.len());
    ast.type_names.push(name);
    return type_id;
}

pub func ast_type_name(ast: Ast, type_id: TypeId) -> std::string {
    if type_id_is_none(type_id) {
        return "";
    }
    return ast.type_names.get(type_id.value);
}

pub func ast_add_expression(
    ast: Ast,
    kind: ExprKind,
    text: std::string,
    left: ExprId,
    right: ExprId,
    first_argument: ExprId,
) -> ExprId {
    let expression: ExprId = ExprId(ast.expr_kinds.len());
    ast.expr_kinds.push(kind);
    ast.expr_texts.push(text);
    ast.expr_left.push(left.value);
    ast.expr_right.push(right.value);
    ast.expr_first_argument.push(first_argument.value);
    ast.expr_next_argument.push(0);
    return expression;
}

pub func ast_expression_kind(ast: Ast, expression: ExprId) -> ExprKind {
    return ast.expr_kinds.get(expression.value);
}

pub func ast_expression_text(ast: Ast, expression: ExprId) -> std::string {
    return ast.expr_texts.get(expression.value);
}

pub func ast_expression_left(ast: Ast, expression: ExprId) -> ExprId {
    return ExprId(ast.expr_left.get(expression.value));
}

pub func ast_expression_right(ast: Ast, expression: ExprId) -> ExprId {
    return ExprId(ast.expr_right.get(expression.value));
}

pub func ast_expression_first_argument(ast: Ast, expression: ExprId) -> ExprId {
    return ExprId(ast.expr_first_argument.get(expression.value));
}

pub func ast_expression_next_argument(ast: Ast, expression: ExprId) -> ExprId {
    return ExprId(ast.expr_next_argument.get(expression.value));
}

pub func ast_set_next_argument(
    ast: Ast,
    expression: ExprId,
    next: ExprId,
) {
    ast.expr_next_argument.set(expression.value, next.value);
}

pub func ast_add_block(ast: Ast, parent: BlockId) -> BlockId {
    let block: BlockId = BlockId(ast.block_first_statement.len());
    ast.block_first_statement.push(0);
    ast.block_last_statement.push(0);
    ast.block_parent.push(parent.value);
    return block;
}

pub func ast_first_statement(ast: Ast, block: BlockId) -> StmtId {
    return StmtId(ast.block_first_statement.get(block.value));
}

pub func ast_block_parent(ast: Ast, block: BlockId) -> BlockId {
    return BlockId(ast.block_parent.get(block.value));
}

pub func ast_append_statement(ast: Ast, block: BlockId, statement: StmtId) {
    let last: StmtId = StmtId(ast.block_last_statement.get(block.value));
    if statement_id_is_none(last) {
        ast.block_first_statement.set(block.value, statement.value);
    } else {
        ast.statement_next.set(last.value, statement.value);
    }
    ast.block_last_statement.set(block.value, statement.value);
}

pub func ast_add_statement(
    ast: Ast,
    kind: StatementKind,
    name: std::string,
    type_id: TypeId,
    expression: ExprId,
    body: BlockId,
    else_body: BlockId,
) -> StmtId {
    let statement: StmtId = StmtId(ast.statement_kinds.len());
    ast.statement_kinds.push(kind);
    ast.statement_names.push(name);
    ast.statement_types.push(type_id.value);
    ast.statement_expressions.push(expression.value);
    ast.statement_targets.push(0);
    ast.statement_bodies.push(body.value);
    ast.statement_else_bodies.push(else_body.value);
    ast.statement_for_initializers.push(0);
    ast.statement_for_steps.push(0);
    ast.statement_next.push(0);
    return statement;
}

pub func ast_statement_kind(ast: Ast, statement: StmtId) -> StatementKind {
    return ast.statement_kinds.get(statement.value);
}

pub func ast_statement_name(ast: Ast, statement: StmtId) -> std::string {
    return ast.statement_names.get(statement.value);
}

pub func ast_statement_label(ast: Ast, statement: StmtId) -> std::string {
    return ast.statement_names.get(statement.value);
}

pub func ast_statement_type(ast: Ast, statement: StmtId) -> TypeId {
    return TypeId(ast.statement_types.get(statement.value));
}

pub func ast_statement_expression(ast: Ast, statement: StmtId) -> ExprId {
    return ExprId(ast.statement_expressions.get(statement.value));
}

pub func ast_set_statement_target(
    ast: Ast,
    statement: StmtId,
    target: ExprId,
) {
    ast.statement_targets.set(statement.value, target.value);
}

pub func ast_statement_target(ast: Ast, statement: StmtId) -> ExprId {
    return ExprId(ast.statement_targets.get(statement.value));
}

pub func ast_statement_body(ast: Ast, statement: StmtId) -> BlockId {
    return BlockId(ast.statement_bodies.get(statement.value));
}

pub func ast_statement_else_body(ast: Ast, statement: StmtId) -> BlockId {
    return BlockId(ast.statement_else_bodies.get(statement.value));
}

pub func ast_set_statement_for_initializer(
    ast: Ast,
    statement: StmtId,
    initializer: StmtId,
) {
    ast.statement_for_initializers.set(statement.value, initializer.value);
}

pub func ast_statement_for_initializer(
    ast: Ast,
    statement: StmtId,
) -> StmtId {
    return StmtId(ast.statement_for_initializers.get(statement.value));
}

pub func ast_set_statement_for_step(
    ast: Ast,
    statement: StmtId,
    step: StmtId,
) {
    ast.statement_for_steps.set(statement.value, step.value);
}

pub func ast_statement_for_step(ast: Ast, statement: StmtId) -> StmtId {
    return StmtId(ast.statement_for_steps.get(statement.value));
}

pub func ast_statement_next(ast: Ast, statement: StmtId) -> StmtId {
    return StmtId(ast.statement_next.get(statement.value));
}

pub func ast_add_parameter(
    ast: Ast,
    name: std::string,
    type_id: TypeId,
) -> ParamId {
    let parameter: ParamId = ParamId(ast.parameter_names.len());
    ast.parameter_names.push(name);
    ast.parameter_types.push(type_id.value);
    ast.parameter_next.push(0);
    return parameter;
}

pub func ast_append_parameter(
    ast: Ast,
    function: FunctionId,
    parameter: ParamId,
) {
    let first: ParamId = ParamId(ast.function_first_parameters.get(function.value));
    if parameter_id_is_none(first) {
        ast.function_first_parameters.set(function.value, parameter.value);
        return;
    }

    mut last: ParamId = first;
    while !parameter_id_is_none(ParamId(ast.parameter_next.get(last.value))) {
        last = ParamId(ast.parameter_next.get(last.value));
    }
    ast.parameter_next.set(last.value, parameter.value);
}

pub func ast_first_parameter(ast: Ast, function: FunctionId) -> ParamId {
    return ParamId(ast.function_first_parameters.get(function.value));
}

pub func ast_parameter_name(ast: Ast, parameter: ParamId) -> std::string {
    return ast.parameter_names.get(parameter.value);
}

pub func ast_parameter_type(ast: Ast, parameter: ParamId) -> TypeId {
    return TypeId(ast.parameter_types.get(parameter.value));
}

pub func ast_parameter_next(ast: Ast, parameter: ParamId) -> ParamId {
    return ParamId(ast.parameter_next.get(parameter.value));
}

pub func ast_add_function(
    ast: Ast,
    name: std::string,
    return_type: TypeId,
    body: BlockId,
) -> FunctionId {
    let first: FunctionId = ast_first_function(ast);
    let function: FunctionId = FunctionId(ast.function_names.len());
    ast.function_names.push(name);
    ast.function_return_types.push(return_type.value);
    ast.function_first_parameters.push(0);
    ast.function_bodies.push(body.value);
    ast.function_next.push(0);

    if !function_id_is_none(first) {
        mut last: FunctionId = first;
        while !function_id_is_none(ast_next_function(ast, last)) {
            last = ast_next_function(ast, last);
        }
        ast.function_next.set(last.value, function.value);
    }
    return function;
}

pub func ast_set_function_return_type(
    ast: Ast,
    function: FunctionId,
    return_type: TypeId,
) {
    ast.function_return_types.set(function.value, return_type.value);
}

pub func ast_set_function_body(
    ast: Ast,
    function: FunctionId,
    body: BlockId,
) {
    ast.function_bodies.set(function.value, body.value);
}

pub func ast_first_function(ast: Ast) -> FunctionId {
    if ast.function_names.len() <= 1 {
        return FunctionId(0);
    }
    return FunctionId(1);
}

pub func ast_next_function(ast: Ast, function: FunctionId) -> FunctionId {
    return FunctionId(ast.function_next.get(function.value));
}

pub func ast_function_name(ast: Ast, function: FunctionId) -> std::string {
    return ast.function_names.get(function.value);
}

pub func ast_function_return_type(ast: Ast, function: FunctionId) -> TypeId {
    return TypeId(ast.function_return_types.get(function.value));
}

pub func ast_function_body(ast: Ast, function: FunctionId) -> BlockId {
    return BlockId(ast.function_bodies.get(function.value));
}

@inline
pub func llvm_token_is(value: std::string, expected: std::string) -> bool {
    let length: usize = io::byte_length(value);
    if length != io::byte_length(expected) {
        return false;
    }
    mut index: usize = 0;
    while index < length {
        if value[index] != expected[index] {
            return false;
        }
        index += 1;
    }
    return true;
}

