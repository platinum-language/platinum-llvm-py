from dataclasses import dataclass, field

from platinum.lexer.tokens import TokenKind
from platinum.parser.ast import (
    ModuleStatement,
    BlockStatement,
    ImportStatement,
    DeclareFunctionStatement,
    VariableDeclarationStatement,
    TypeAliasStatement,
    StructStatement,
    EnumStatement,
    InterfaceStatement,
    ClassStatement,
    IfStatement,
    WhileStatement,
    ForStatement,
    LoopStatement,
    DoWhileStatement,
    BreakStatement,
    ContinueStatement,
    ReturnStatement,
    ExpressionStatement,
    LiteralExpression,
    NameExpression,
    CallExpression,
    MemberExpression,
    IndexExpression,
    UnaryExpression,
    UnaryOperator,
    BinaryExpression,
    BinaryOperator,
    TernaryExpression,
    AssignmentExpression,
    LambdaExpression,
    MacroInvocationExpression,
    MacroDeclarationStatement,
    Type,
    TupleType,
    FuncType,
    UnionType,
    EnumSubsetType,
    PointerType,
    ReferenceType,
    ArrayType,
)
from platinum.semantic.diagnostics import SemanticDiagnostic, Severity
from platinum.semantic.symbols import Scope, ScopeKind, Symbol, SymbolKind
from platinum.semantic.types import (
    SemanticType,
    BUILTIN_TYPES,
    UNKNOWN,
    ERROR,
    named,
    are_compatible,
)


@dataclass
class SemanticResult:
    """Result of semantic analysis."""

    ok: bool = True
    diagnostics: list[SemanticDiagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[SemanticDiagnostic]:
        return [item for item in self.diagnostics if item.severity is Severity.ERROR]


class SemanticAnalyzer:
    """Walk AST declarations and expressions and collect semantic diagnostics."""

    def __init__(self, modules: dict[str, "Scope"] | None = None) -> None:
        self.diagnostics: list[SemanticDiagnostic] = []
        self.root: Scope | None = None
        self._module: ModuleStatement | None = None
        self._modules = modules or {}
        self._current_node: object | None = None

    def analyze(self, module: ModuleStatement) -> SemanticResult:
        self.diagnostics = []
        self.root = Scope(parent=None, kind=ScopeKind.MODULE)
        self._module = module
        self._register_builtins(self.root)
        self._collect_module_symbols(module)
        self._check_module(module)
        return SemanticResult(
            ok=not any(item.severity is Severity.ERROR for item in self.diagnostics),
            diagnostics=list(self.diagnostics),
        )

    def _register_builtins(self, scope: Scope) -> None:
        for name, type_value in BUILTIN_TYPES.items():
            scope.symbols[name] = Symbol(
                name,
                SymbolKind.TYPE,
                resolved_type=type_value,
            )
        scope.symbols["debug::print"] = Symbol(
            "debug::print",
            SymbolKind.FUNCTION,
            resolved_type=SemanticType("function", arguments=(named("void"),)),
        )

    def _diagnose(
        self,
        message: str,
        source_path: str = "<unknown>",
        node: object | None = None,
    ) -> None:
        span_node = node or self._current_node
        line = column = end_line = end_column = None
        if span_node is not None:
            line = getattr(span_node, "line", 0) or None
            column = getattr(span_node, "column", 0) or None
            end_line = getattr(span_node, "end_line", 0) or line
            end_column = getattr(span_node, "end_column", 0) or column
        self.diagnostics.append(
            SemanticDiagnostic(
                message=message,
                source_path=source_path,
                line=line,
                column=column,
                end_line=end_line,
                end_column=end_column,
            )
        )

    def _collect_module_symbols(self, module: ModuleStatement) -> None:
        assert self.root is not None
        for imp in module.imports:
            name = imp.alias or imp.module_path.parts[-1]
            kind = SymbolKind.IMPORT
            module_id = "::".join(imp.module_path.parts)
            target_scope: Scope | None = None
            if self._modules:
                if module_id not in self._modules:
                    self._diagnose(f"unknown module '{module_id}'", module.source_path, imp)
                else:
                    target_scope = self._modules[module_id]
            if imp.names:
                for imported_name in imp.names:
                    bound_name = imp.aliases.get(imported_name, imported_name)
                    resolved_type = None
                    if target_scope is not None:
                        export = target_scope.lookup(imported_name)
                        if export is None or export.visibility != "pub":
                            self._diagnose(
                                f"module '{module_id}' has no public export '{imported_name}'",
                                module.source_path,
                                imp,
                            )
                        else:
                            resolved_type = export.resolved_type
                    symbol = Symbol(bound_name, kind, imp, resolved_type=resolved_type)
                    if not self.root.add(symbol):
                        self._diagnose(
                            f"duplicate declaration '{bound_name}'",
                            module.source_path,
                            imp,
                        )
            else:
                if not self.root.add(Symbol(name, kind, imp)):
                    self._diagnose(
                        f"duplicate declaration '{name}'",
                        module.source_path,
                        imp,
                    )

        for statement in module.statements.statements:
            kind = self._top_level_symbol_kind(statement)
            if kind is None:
                continue
            name = getattr(statement, "name", None)
            if not name:
                continue
            name = str(name)
            symbol = Symbol(
                name,
                kind,
                statement,
                attributes=getattr(statement, "attributes", []),
                visibility=getattr(statement, "visibility", "pub"),
            )
            if isinstance(statement, DeclareFunctionStatement):
                signature_scope = Scope(parent=self.root, kind=ScopeKind.FUNCTION)
                for type_param in statement.type_parameters:
                    signature_scope.add(Symbol(
                        type_param,
                        SymbolKind.TYPE_PARAMETER,
                        resolved_type=named(type_param),
                    ))
                params: list[SemanticType] = []
                for param in statement.parameters.positional:
                    params.append(self._resolve_ast_type(param.type, signature_scope, module.source_path))
                for param in statement.parameters.default:
                    params.append(self._resolve_ast_type(param.type, signature_scope, module.source_path))
                return_type = (
                    self._resolve_ast_type(statement.return_type, signature_scope, module.source_path)
                    if statement.return_type is not None
                    else named("void")
                )
                symbol.resolved_type = SemanticType(
                    "function",
                    arguments=tuple(params) + (return_type,),
                )
            elif isinstance(statement, (StructStatement, EnumStatement, InterfaceStatement, ClassStatement)):
                symbol.resolved_type = named(name)
            elif isinstance(statement, TypeAliasStatement):
                symbol.resolved_type = self._resolve_ast_type(
                    statement.aliased_type,
                    self.root,
                    module.source_path,
                )
            if not self.root.add(symbol):
                self._diagnose(
                    f"duplicate declaration '{name}'",
                    module.source_path,
                )

    def _top_level_symbol_kind(self, statement):
        mapping = {
            TypeAliasStatement: SymbolKind.TYPE,
            StructStatement: SymbolKind.STRUCT,
            EnumStatement: SymbolKind.ENUM,
            InterfaceStatement: SymbolKind.INTERFACE,
            ClassStatement: SymbolKind.CLASS,
            DeclareFunctionStatement: SymbolKind.FUNCTION,
            MacroDeclarationStatement: SymbolKind.MACRO,
        }
        return mapping.get(type(statement))

    def _check_module(self, module: ModuleStatement) -> None:
        assert self.root is not None
        for imp in module.imports:
            self._check_import(imp, module.source_path)
        for statement in module.statements.statements:
            self._check_statement(statement, self.root, module.source_path)

    def _check_import(self, imp: ImportStatement, source_path: str) -> None:
        if not imp.module_path.parts:
            self._diagnose("empty import path", source_path)

    def _resolve_ast_type(self, type_node, scope: Scope, source_path: str) -> SemanticType:
        if type_node is None:
            return UNKNOWN
        if isinstance(type_node, UnionType):
            parts = [
                self._resolve_ast_type(item, scope, source_path)
                for item in type_node.alternatives
            ]
            return SemanticType("union", arguments=tuple(parts))
        if isinstance(type_node, TupleType):
            parts = [
                self._resolve_ast_type(item, scope, source_path)
                for item in type_node.elements
            ]
            return SemanticType("tuple", arguments=tuple(parts))
        if isinstance(type_node, FuncType):
            params = tuple(
                self._resolve_ast_type(item, scope, source_path)
                for item in type_node.params
            )
            return_type = (
                self._resolve_ast_type(type_node.return_type, scope, source_path)
                if type_node.return_type is not None
                else named("void")
            )
            return SemanticType("function", arguments=params + (return_type,))
        if isinstance(type_node, PointerType):
            pointee = self._resolve_ast_type(type_node.pointee, scope, source_path)
            return SemanticType("pointer", arguments=(pointee,))
        if isinstance(type_node, ReferenceType):
            referenced = self._resolve_ast_type(type_node.referenced, scope, source_path)
            return SemanticType("reference", arguments=(referenced,))
        if isinstance(type_node, ArrayType):
            element = self._resolve_ast_type(type_node.element, scope, source_path)
            return SemanticType("array", arguments=(element,))
        if isinstance(type_node, EnumSubsetType):
            enum_name = str(type_node.enum_path)
            enum_symbol = scope.lookup(enum_name)
            if enum_symbol is None:
                self._diagnose(f"unknown enum type '{enum_name}'", source_path)
                return ERROR
            variants = set(type_node.variants)
            if isinstance(enum_symbol.node, EnumStatement):
                known = {variant.name for variant in enum_symbol.node.variants}
                unknown = sorted(variants - known)
                for variant in unknown:
                    self._diagnose(
                        f"unknown variant '{variant}' in enum '{enum_name}'",
                        source_path,
                    )
            return SemanticType("enum-subset", name=enum_name)
        if isinstance(type_node, Type):
            name = "::".join(type_node.name_path.parts) if type_node.name_path is not None else ""
            arguments = tuple(
                self._resolve_ast_type(arg, scope, source_path)
                for arg in type_node.arguments
            )
            if len(type_node.name_path.parts) >= 2:
                enum_name = "::".join(type_node.name_path.parts[:-1])
                enum_symbol = scope.lookup(enum_name)
                if isinstance(enum_symbol.node if enum_symbol is not None else None, EnumStatement):
                    enum_node = enum_symbol.node
                    variant_name = type_node.name_path.parts[-1]
                    if any(variant.name == variant_name for variant in enum_node.variants):
                        return named(str(enum_node.name))
            if name in BUILTIN_TYPES:
                base = BUILTIN_TYPES[name]
                if arguments:
                    return named(name, arguments)
                return base
            symbol = scope.lookup(name)
            if symbol is None:
                self._diagnose(f"unknown type '{name}'", source_path)
                return ERROR
            expected_arity = len(getattr(symbol.node, "type_parameters", ()) or ()) if symbol.node is not None else 0
            if expected_arity and len(arguments) != expected_arity:
                self._diagnose(
                    f"type '{name}' expects {expected_arity} generic arguments, got {len(arguments)}",
                    source_path,
                )
            if symbol.resolved_type is not None:
                if arguments:
                    return named(name, arguments)
                return symbol.resolved_type
            return named(name, arguments)
        return UNKNOWN

    def _literal_type(self, expr: LiteralExpression) -> SemanticType:
        token = expr.token
        kind = token.kind
        value = token.value or ""
        if kind is TokenKind.BOOLEAN:
            return named("bool")
        if kind is TokenKind.NULL:
            return named("null")
        if kind is TokenKind.STRING:
            return named("std::string")
        if kind is TokenKind.CHAR:
            return named("char")
        if kind is TokenKind.FLOAT:
            suffix = value.lower().rsplit("f", 1)[-1] if "f" in value.lower() else ""
            return named(f"f{suffix}") if suffix.isdigit() else named("f64")
        if kind is TokenKind.INTEGER:
            if value.endswith("usize"):
                return named("usize")
            if value.endswith("isize"):
                return named("isize")
            for suffix in ("u64", "u32", "u16", "u8", "i64", "i32", "i16", "i8"):
                if value.lower().endswith(suffix):
                    return named(suffix)
            return named("i32")
        return UNKNOWN

    def _infer_assignment_target(self, expr, scope: Scope, source_path: str) -> SemanticType:
        if isinstance(expr, NameExpression):
            name = "::".join(expr.path.parts)
            symbol = scope.lookup(name)
            if symbol is None:
                symbol = scope.lookup(expr.path.parts[-1])
            if symbol is None:
                self._diagnose(f"unknown name '{name}'", source_path)
                return ERROR
            if symbol.kind is SymbolKind.VARIABLE and not symbol.mutable:
                self._diagnose(
                    f"cannot assign to immutable variable '{symbol.name}'",
                    source_path,
                )
            return symbol.resolved_type or UNKNOWN
        if isinstance(expr, MemberExpression):
            return self._infer_expression(expr, scope, source_path)
        if isinstance(expr, IndexExpression):
            return self._infer_expression(expr, scope, source_path)
        if isinstance(expr, UnaryExpression) and expr.operator is UnaryOperator.POINTER_DEREFERENCE:
            return self._infer_expression(expr, scope, source_path)
        self._diagnose("invalid assignment target", source_path)
        return ERROR

    def _infer_expression(self, expr, scope: Scope, source_path: str) -> SemanticType:
        previous_node = self._current_node
        self._current_node = expr
        try:
            return self._infer_expression_inner(expr, scope, source_path)
        finally:
            self._current_node = previous_node

    def _infer_expression_inner(self, expr, scope: Scope, source_path: str) -> SemanticType:
        if expr is None:
            return UNKNOWN
        if isinstance(expr, LiteralExpression):
            return self._literal_type(expr)
        if isinstance(expr, NameExpression):
            name = "::".join(expr.path.parts)
            symbol = scope.lookup(name)
            if symbol is None:
                symbol = scope.lookup(expr.path.parts[-1])
            if symbol is not None and symbol.kind is SymbolKind.VARIABLE:
                owner = scope
                found_initialized = False
                while owner is not None:
                    if owner.kind is ScopeKind.CLASS:
                        found_initialized = True
                        break
                    if symbol.name in owner.initialized:
                        found_initialized = True
                        break
                    if owner.symbols.get(symbol.name) is symbol:
                        break
                    owner = owner.parent
                if not found_initialized:
                    self._diagnose(
                        f"variable '{symbol.name}' is used before it is initialized",
                        source_path,
                    )
            if symbol is None and len(expr.path.parts) >= 2:
                enum_symbol = scope.lookup(expr.path.parts[0])
                if isinstance(enum_symbol.node if enum_symbol is not None else None, EnumStatement):
                    enum_node = enum_symbol.node
                    variant_name = expr.path.parts[-1]
                    if any(variant.name == variant_name for variant in enum_node.variants):
                        return named(str(enum_node.name))
            if symbol is None:
                self._diagnose(f"unknown name '{name}'", source_path)
                return ERROR
            return symbol.resolved_type or UNKNOWN
        if isinstance(expr, LambdaExpression):
            params = tuple(
                self._resolve_ast_type(param.type, scope, source_path)
                for param in expr.parameters.positional
            )
            for param in expr.parameters.default:
                params += (
                    self._resolve_ast_type(param.type, scope, source_path),
                )
            return_type = (
                self._resolve_ast_type(expr.return_type, scope, source_path)
                if expr.return_type is not None
                else named("void")
            )
            lambda_scope = Scope(parent=scope, kind=ScopeKind.FUNCTION)
            lambda_scope.symbols["__return_type"] = Symbol(
                "__return_type",
                SymbolKind.TYPE,
                resolved_type=return_type,
            )
            for param in expr.parameters.positional:
                lambda_scope.add(Symbol(
                    param.name,
                    SymbolKind.PARAMETER,
                    type_annotation=param.type,
                    resolved_type=self._resolve_ast_type(param.type, scope, source_path),
                ))
            for param in expr.parameters.default:
                lambda_scope.add(Symbol(
                    param.name,
                    SymbolKind.PARAMETER,
                    type_annotation=param.type,
                    resolved_type=self._resolve_ast_type(param.type, scope, source_path),
                ))
            self._check_block(expr.body, lambda_scope, source_path)
            return SemanticType("function", arguments=params + (return_type,))
        if isinstance(expr, AssignmentExpression):
            target_type = self._infer_assignment_target(expr.target, scope, source_path)
            value_type = self._infer_expression(expr.value, scope, source_path)
            if isinstance(expr.target, NameExpression):
                target_name = expr.target.path.parts[-1]
                owner = scope
                while owner is not None:
                    if target_name in owner.symbols:
                        owner.initialized.add(target_name)
                        break
                    owner = owner.parent
            if isinstance(expr.target, NameExpression):
                target_name = expr.target.path.parts[-1]
                target_symbol = scope.lookup(target_name)
                if target_symbol is not None and not target_symbol.mutable:
                    if target_symbol.kind is SymbolKind.VARIABLE:
                        self._diagnose(
                            f"cannot assign to immutable variable '{target_name}'",
                            source_path,
                        )
            if isinstance(expr.target, MemberExpression):
                object_type = self._infer_expression(expr.target.object, scope, source_path)
                symbol = scope.lookup(object_type.name) if object_type.kind == "named" else None
                if isinstance(symbol.node if symbol is not None else None, StructStatement):
                    field = next(
                        (item for item in symbol.node.fields if item.name == expr.target.member),
                        None,
                    )
                    if field is not None and not getattr(field, "mutable", False):
                        self._diagnose(
                            f"cannot assign to immutable member '{expr.target.member}'",
                            source_path,
                        )
            if not are_compatible(target_type, value_type):
                self._diagnose(
                    f"type mismatch in assignment: cannot assign '{value_type}' to '{target_type}'",
                    source_path,
                )
            return value_type
        if isinstance(expr, UnaryExpression):
            operand = self._infer_expression(expr.operand, scope, source_path)
            if expr.operator is UnaryOperator.LOGIC_NOT:
                return named("bool")
            if expr.operator is UnaryOperator.POINTER_ADDRESS:
                return SemanticType("pointer", arguments=(operand,))
            if expr.operator is UnaryOperator.POINTER_DEREFERENCE:
                if operand.kind == "pointer":
                    return operand.arguments[0]
                if operand.kind == "reference":
                    return operand.arguments[0]
                self._diagnose("dereference operand is not a pointer or reference", source_path)
                return ERROR
            return operand
        if isinstance(expr, BinaryExpression):
            left = self._infer_expression(expr.left, scope, source_path)
            right = self._infer_expression(expr.right, scope, source_path)
            if expr.operator in (
                BinaryOperator.EQUAL,
                BinaryOperator.NOT_EQUAL,
                BinaryOperator.LESS,
                BinaryOperator.LESS_EQUAL,
                BinaryOperator.GREATER,
                BinaryOperator.GREATER_EQUAL,
                BinaryOperator.LOGIC_AND,
                BinaryOperator.LOGIC_OR,
            ):
                if expr.operator in (BinaryOperator.LOGIC_AND, BinaryOperator.LOGIC_OR):
                    if left.name != "bool" or right.name != "bool":
                        self._diagnose("logical operators require bool operands", source_path)
                return named("bool")
            if not are_compatible(left, right):
                self._diagnose(
                    f"type mismatch in binary expression: '{left}' and '{right}'",
                    source_path,
                )
            return left
        if isinstance(expr, TernaryExpression):
            condition = self._infer_expression(expr.condition, scope, source_path)
            if condition != named("bool") and condition.kind != "unknown":
                self._diagnose("ternary condition must be bool", source_path)
            true_type = self._infer_expression(expr.true_expr, scope, source_path)
            false_type = self._infer_expression(expr.false_expr, scope, source_path)
            if not are_compatible(true_type, false_type):
                self._diagnose(
                    f"ternary branches have incompatible types '{true_type}' and '{false_type}'",
                    source_path,
                )
            return true_type
        if isinstance(expr, MemberExpression):
            object_type = self._infer_expression(expr.object, scope, source_path)
            if object_type.kind == "named":
                symbol = scope.lookup(object_type.name)
                if symbol is not None and isinstance(symbol.node, (StructStatement, ClassStatement)):
                    owner = symbol.node
                    if isinstance(owner, StructStatement):
                        field = next((item for item in owner.fields if item.name == expr.member), None)
                        if field is not None:
                            return self._resolve_ast_type(field.type, scope, source_path)
                    if isinstance(owner, ClassStatement):
                        for member in owner.body.statements:
                            if isinstance(member, VariableDeclarationStatement) and member.name == expr.member:
                                visibility = getattr(member, "visibility", "pub")
                                if not self._can_access_member(scope, owner, visibility):
                                    self._diagnose(
                                        f"member '{expr.member}' of '{owner.name}' is {visibility}",
                                        source_path,
                                    )
                                return self._resolve_ast_type(member.var_type, scope, source_path)
                            if isinstance(member, DeclareFunctionStatement) and member.name == expr.member:
                                visibility = getattr(member, "visibility", "pub")
                                if not self._can_access_member(scope, owner, visibility):
                                    self._diagnose(
                                        f"member '{expr.member}' of '{owner.name}' is {visibility}",
                                        source_path,
                                    )
                                params = tuple(
                                    self._resolve_ast_type(param.type, scope, source_path)
                                    for param in member.parameters.positional
                                )
                                for param in member.parameters.default:
                                    params += (self._resolve_ast_type(param.type, scope, source_path),)
                                return_type = (
                                    self._resolve_ast_type(member.return_type, scope, source_path)
                                    if member.return_type is not None
                                    else named("void")
                                )
                                return SemanticType("function", arguments=params + (return_type,))
            self._diagnose(f"unknown member '{expr.member}' on type '{object_type}'", source_path)
            return ERROR
        if isinstance(expr, IndexExpression):
            object_type = self._infer_expression(expr.object, scope, source_path)
            index_type = self._infer_expression(expr.index, scope, source_path)
            if index_type.kind == "named" and index_type.name not in (
                "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "usize", "isize"
            ):
                self._diagnose("array/tuple index must be an integer", source_path)
            if object_type.kind == "array":
                index_value = None
                if isinstance(expr.index, LiteralExpression):
                    try:
                        index_value = int(expr.index.token.value)
                    except (TypeError, ValueError):
                        index_value = None
                elif isinstance(expr.index, UnaryExpression):
                    if (
                        expr.index.operator is UnaryOperator.NEGATION
                        and isinstance(expr.index.operand, LiteralExpression)
                    ):
                        try:
                            index_value = -int(expr.index.operand.token.value)
                        except (TypeError, ValueError):
                            index_value = None
                if index_value is not None and isinstance(expr.object, NameExpression):
                    array_symbol = scope.lookup(expr.object.path.parts[-1])
                    if array_symbol is not None and array_symbol.array_size is not None:
                        if index_value < 0 or index_value >= array_symbol.array_size:
                            self._diagnose(
                                f"array index {index_value} out of bounds for size {array_symbol.array_size}",
                                source_path,
                            )
                return object_type.arguments[0]
            if object_type.kind == "tuple":
                return UNKNOWN
            self._diagnose(f"type '{object_type}' does not support indexing", source_path)
            return ERROR
        if isinstance(expr, MacroInvocationExpression):
            if expr.expansion is not None:
                return self._infer_expression(expr.expansion, scope, source_path)
            self._diagnose(f"unknown macro '${expr.name}'", source_path, expr)
            return ERROR
        if isinstance(expr, CallExpression):
            return self._infer_call(expr, scope, source_path)
        return UNKNOWN

    def _infer_call(self, expr: CallExpression, scope: Scope, source_path: str) -> SemanticType:
        minimum_arguments: int | None = None
        maximum_arguments: int | None = None
        if isinstance(expr.callee, list):
            callee_type = self._infer_expression(expr.callee, scope, source_path)
        elif hasattr(expr.callee, "__dict__") and hasattr(expr.callee, "parts"):
            callee_type = UNKNOWN
            name = "::".join(expr.callee.parts)
            if name == "debug::print":
                for argument in expr.arguments:
                    self._infer_expression(argument, scope, source_path)
                return named("void")
            symbol = scope.lookup(name)
            if symbol is None:
                symbol = scope.lookup(expr.callee.parts[-1])
            if symbol is not None and symbol.kind in (
                SymbolKind.STRUCT,
                SymbolKind.CLASS,
                SymbolKind.ENUM,
            ):
                constructed = named(str(symbol.node.name if hasattr(symbol.node, "name") else symbol.name))
                for argument in expr.arguments:
                    self._infer_expression(argument, scope, source_path)
                return constructed
            elif symbol is not None and symbol.resolved_type is not None:
                callee_type = symbol.resolved_type
                if isinstance(symbol.node, DeclareFunctionStatement):
                    minimum_arguments = len(symbol.node.parameters.positional)
                    maximum_arguments = minimum_arguments + len(symbol.node.parameters.default)
            elif len(expr.callee.parts) >= 2:
                prefix = expr.callee.parts[0]
                prefix_symbol = scope.lookup(prefix)
                if isinstance(prefix_symbol.node if prefix_symbol is not None else None, ImportStatement):
                    callee_type = ERROR
                    for argument in expr.arguments:
                        self._infer_expression(argument, scope, source_path)
                    return UNKNOWN
            if symbol is None:
                enum_symbol = scope.lookup(expr.callee.parts[0]) if len(expr.callee.parts) >= 2 else None
                if isinstance(enum_symbol.node if enum_symbol is not None else None, EnumStatement):
                    enum_node = enum_symbol.node
                    variant_name = expr.callee.parts[-1]
                    if any(variant.name == variant_name for variant in enum_node.variants):
                        constructed = named(str(enum_node.name))
                        for argument in expr.arguments:
                            self._infer_expression(argument, scope, source_path)
                        return constructed
            if callee_type is UNKNOWN:
                prefix = expr.callee.parts[0] if expr.callee.parts else ""
                prefix_symbol = scope.lookup(prefix)
                if not isinstance(prefix_symbol.node if prefix_symbol is not None else None, ImportStatement):
                    self._diagnose(f"unknown function '{name}'", source_path)
                    callee_type = ERROR
        else:
            callee_type = self._infer_expression(expr.callee, scope, source_path)
        if callee_type.kind != "function":
            self._diagnose("callee is not a function", source_path)
            return ERROR
        params = callee_type.arguments[:-1]
        return_type = callee_type.arguments[-1]
        substitutions: dict[str, SemanticType] = {}
        for param, argument in zip(params, expr.arguments):
            if param.kind == "named" and param.name not in BUILTIN_TYPES:
                substitutions[param.name] = self._infer_expression(argument, scope, source_path)
        if return_type.kind == "named" and return_type.name in substitutions:
            return_type = substitutions[return_type.name]
        argument_count = len(expr.arguments)
        if minimum_arguments is not None and maximum_arguments is not None:
            if argument_count < minimum_arguments or argument_count > maximum_arguments:
                self._diagnose(
                    f"function called with {argument_count} arguments; expected {minimum_arguments} to {maximum_arguments}",
                    source_path,
                )
                return return_type
        elif argument_count != len(params):
            self._diagnose(
                f"function called with {argument_count} arguments; expected {len(params)}",
                source_path,
            )
            return return_type
        for index, (argument, expected) in enumerate(zip(expr.arguments, params), 1):
            actual = self._infer_expression(argument, scope, source_path)
            substituted_expected = substitutions.get(expected.name, expected) if expected.kind == "named" else expected
            if not are_compatible(substituted_expected, actual):
                self._diagnose(
                    f"argument {index}: expected '{substituted_expected}', got '{actual}'",
                    source_path,
                )
        return return_type

    def _check_statement(self, statement, scope: Scope, source_path: str) -> None:
        previous_node = self._current_node
        self._current_node = statement
        try:
            self._check_statement_inner(statement, scope, source_path)
        finally:
            self._current_node = previous_node

    def _check_statement_inner(self, statement, scope: Scope, source_path: str) -> None:
        if isinstance(statement, DeclareFunctionStatement):
            function_scope = Scope(parent=scope, kind=ScopeKind.FUNCTION)
            for type_param in statement.type_parameters:
                function_scope.add(Symbol(
                    type_param,
                    SymbolKind.TYPE_PARAMETER,
                    resolved_type=named(type_param),
                ))
            seen_params: set[str] = set()
            params: list[SemanticType] = []
            for param in statement.parameters.positional:
                if param.name in seen_params:
                    self._diagnose(f"duplicate parameter '{param.name}'", source_path)
                seen_params.add(param.name)
                param_type = self._resolve_ast_type(param.type, function_scope, source_path)
                function_scope.add(Symbol(
                    param.name,
                    SymbolKind.PARAMETER,
                    type_annotation=param.type,
                    resolved_type=param_type,
                ))
                params.append(param_type)
            for param in statement.parameters.default:
                if param.name in seen_params:
                    self._diagnose(f"duplicate parameter '{param.name}'", source_path)
                seen_params.add(param.name)
                param_type = self._resolve_ast_type(param.type, function_scope, source_path)
                function_scope.add(Symbol(
                    param.name,
                    SymbolKind.PARAMETER,
                    type_annotation=param.type,
                    resolved_type=param_type,
                ))
                params.append(param_type)
                default_type = self._infer_expression(param.default_value, function_scope, source_path)
                if not are_compatible(param_type, default_type):
                    self._diagnose(
                        f"default parameter '{param.name}' has type '{default_type}', expected '{param_type}'",
                        source_path,
                    )
            return_type = (
                self._resolve_ast_type(statement.return_type, function_scope, source_path)
                if statement.return_type is not None
                else named("void")
            )
            function_scope.symbols["__return_type"] = Symbol(
                "__return_type",
                SymbolKind.TYPE,
                resolved_type=return_type,
            )
            if statement.body is not None:
                self._check_block(statement.body, function_scope, source_path)
                if return_type.name != "void" and not self._block_has_return(statement.body):
                    self._diagnose(
                        f"non-void function '{statement.name}' does not return on all paths",
                        source_path,
                    )
            return

        if isinstance(statement, VariableDeclarationStatement):
            var_type = (
                self._resolve_ast_type(statement.var_type, scope, source_path)
                if statement.var_type is not None
                else UNKNOWN
            )
            if statement.initializer is not None:
                init_type = self._infer_expression(statement.initializer, scope, source_path)
                if var_type.kind == "unknown":
                    var_type = init_type
                elif not are_compatible(var_type, init_type):
                    self._diagnose(
                        f"variable '{statement.name}' has type '{var_type}', initializer has type '{init_type}'",
                        source_path,
                    )
            if var_type.kind == "unknown" and statement.initializer is None:
                self._diagnose(
                    f"variable '{statement.name}' has no type and no initializer",
                    source_path,
                )
            symbol = Symbol(
                statement.name,
                SymbolKind.VARIABLE,
                statement,
                type_annotation=statement.var_type,
                resolved_type=var_type,
                visibility=getattr(statement, "visibility", "pub"),
                mutable=statement.keyword == "mut",
            )
            if isinstance(statement.var_type, ArrayType) and statement.var_type.size is not None:
                size_expr = statement.var_type.size
                if isinstance(size_expr, LiteralExpression):
                    try:
                        symbol.array_size = int(size_expr.token.value)
                    except (TypeError, ValueError):
                        symbol.array_size = None
            if not scope.add(symbol):
                self._diagnose(f"duplicate declaration '{statement.name}'", source_path)
            if statement.initializer is not None:
                scope.initialized.add(statement.name)
            return

        if isinstance(statement, (StructStatement, EnumStatement, InterfaceStatement, ClassStatement)):
            if isinstance(statement, StructStatement):
                fields_scope = Scope(parent=scope, kind=ScopeKind.CLASS)
                for field in statement.fields:
                    field_type = self._resolve_ast_type(field.type, scope, source_path)
                    if not fields_scope.add(Symbol(
                        field.name,
                        SymbolKind.FIELD,
                        type_annotation=field.type,
                        resolved_type=field_type,
                    )):
                        self._diagnose(f"duplicate struct field '{field.name}'", source_path)
            elif isinstance(statement, EnumStatement):
                seen = set()
                enum_scope = Scope(parent=scope, kind=ScopeKind.CLASS)
                for type_param in getattr(statement, "type_parameters", ()) or ():
                    enum_scope.add(Symbol(
                        type_param,
                        SymbolKind.TYPE_PARAMETER,
                        resolved_type=named(type_param),
                    ))
                discriminants: dict[int, str] = {}
                for variant in statement.variants:
                    if variant.name in seen:
                        self._diagnose(f"duplicate enum variant '{variant.name}'", source_path)
                    seen.add(variant.name)
                    for field_type in variant.fields:
                        self._resolve_ast_type(field_type, enum_scope, source_path)
                    if variant.value is not None:
                        value_type = self._infer_expression(variant.value, enum_scope, source_path)
                        if value_type.kind == "named" and value_type.name not in (
                            "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "usize", "isize"
                        ):
                            self._diagnose(
                                f"enum discriminant for '{variant.name}' must be an integer, got '{value_type}'",
                                source_path,
                            )
                        if isinstance(variant.value, LiteralExpression):
                            try:
                                discriminant = int(variant.value.token.value)
                            except (TypeError, ValueError):
                                discriminant = None
                            if discriminant is not None:
                                if discriminant in discriminants:
                                    self._diagnose(
                                        f"duplicate enum discriminant {discriminant} for '{variant.name}' and '{discriminants[discriminant]}'",
                                        source_path,
                                    )
                                else:
                                    discriminants[discriminant] = variant.name
            elif isinstance(statement, InterfaceStatement):
                seen = set()
                for method in statement.methods:
                    if method.name in seen:
                        self._diagnose(
                            f"duplicate interface method '{method.name}'",
                            source_path,
                        )
                    seen.add(method.name)
            elif isinstance(statement, ClassStatement):
                class_scope = Scope(parent=scope, kind=ScopeKind.CLASS)
                statement._semantic_scope = class_scope
                for type_param in statement.type_parameters:
                    class_scope.add(Symbol(
                        type_param,
                        SymbolKind.TYPE_PARAMETER,
                        resolved_type=named(type_param),
                    ))
                self._check_inheritance_cycle(statement, scope, source_path)
                seen_bases: set[str] = set()
                for base_path, base_args in statement.bases:
                    base_name = "::".join(base_path.parts)
                    if base_name in seen_bases:
                        self._diagnose(f"duplicate base type '{base_name}'", source_path)
                    seen_bases.add(base_name)
                    base_symbol = scope.lookup(base_name)
                    if base_symbol is None:
                        self._diagnose(f"unknown base type '{base_name}'", source_path)
                        continue
                    if isinstance(base_symbol.node, (ClassStatement, EnumStatement)):
                        expected_arity = len(getattr(base_symbol.node, "type_parameters", ()) or ())
                        if base_symbol.kind is SymbolKind.CLASS and expected_arity and len(base_args) != expected_arity:
                            self._diagnose(
                                f"base '{base_name}' expects {expected_arity} generic arguments, got {len(base_args)}",
                                source_path,
                            )
                    if isinstance(base_symbol.node, InterfaceStatement):
                        implemented = self._collect_class_methods(statement, scope, source_path)
                        for method in base_symbol.node.methods:
                            if method.name not in implemented:
                                self._diagnose(
                                    f"class '{statement.name}' does not implement interface method '{method.name}'",
                                    source_path,
                                )
                                continue
                            actual = implemented[method.name][0]
                            expected_params = tuple(
                                self._resolve_ast_type(p.type, scope, source_path)
                                for p in method.parameters.positional
                            ) + tuple(
                                self._resolve_ast_type(p.type, scope, source_path)
                                for p in method.parameters.default
                            )
                            expected_return = (
                                self._resolve_ast_type(method.return_type, scope, source_path)
                                if method.return_type is not None
                                else named("void")
                            )
                            expected = SemanticType("function", arguments=expected_params + (expected_return,))
                            if actual.arguments != expected.arguments:
                                self._diagnose(
                                    f"method '{method.name}' signature mismatch in class '{statement.name}'",
                                    source_path,
                                )
                for member in statement.body.statements:
                    self._check_statement(member, class_scope, source_path)
            return

        if isinstance(statement, IfStatement):
            condition_type = self._infer_expression(statement.condition, scope, source_path)
            if condition_type != named("bool") and condition_type.kind != "unknown":
                self._diagnose("if condition must be bool", source_path)
            if isinstance(statement.then_branch, BlockStatement):
                self._check_block(statement.then_branch, Scope(parent=scope), source_path)
            else:
                self._check_statement(statement.then_branch, scope, source_path)
            if statement.else_branch is not None:
                if isinstance(statement.else_branch, BlockStatement):
                    self._check_block(statement.else_branch, Scope(parent=scope), source_path)
                else:
                    self._check_statement(statement.else_branch, scope, source_path)
            return

        if isinstance(statement, WhileStatement):
            condition_type = self._infer_expression(statement.condition, scope, source_path)
            if condition_type != named("bool") and condition_type.kind != "unknown":
                self._diagnose("while condition must be bool", source_path)
            loop_scope = Scope(parent=scope, kind=ScopeKind.LOOP)
            if statement.label is not None:
                loop_scope.add_label(statement.label, statement)
            if isinstance(statement.body, BlockStatement):
                self._check_block(statement.body, loop_scope, source_path)
            else:
                self._check_statement(statement.body, loop_scope, source_path)
            return

        if isinstance(statement, ForStatement):
            loop_scope = Scope(parent=scope, kind=ScopeKind.LOOP)
            if statement.label is not None:
                loop_scope.add_label(statement.label, statement)
            if statement.init is not None:
                self._check_statement(statement.init, loop_scope, source_path)
            if statement.condition is not None:
                condition_type = self._infer_expression(statement.condition, loop_scope, source_path)
                if condition_type != named("bool") and condition_type.kind != "unknown":
                    self._diagnose("for condition must be bool", source_path)
            if statement.step is not None:
                self._infer_expression(statement.step, loop_scope, source_path)
            if isinstance(statement.body, BlockStatement):
                self._check_block(statement.body, loop_scope, source_path)
            else:
                self._check_statement(statement.body, loop_scope, source_path)
            return

        if isinstance(statement, LoopStatement):
            loop_scope = Scope(parent=scope, kind=ScopeKind.LOOP)
            if statement.label is not None:
                loop_scope.add_label(statement.label, statement)
            if isinstance(statement.body, BlockStatement):
                self._check_block(statement.body, loop_scope, source_path)
            else:
                self._check_statement(statement.body, loop_scope, source_path)
            return

        if isinstance(statement, DoWhileStatement):
            loop_scope = Scope(parent=scope, kind=ScopeKind.LOOP)
            if statement.label is not None:
                loop_scope.add_label(statement.label, statement)
            if isinstance(statement.body, BlockStatement):
                self._check_block(statement.body, loop_scope, source_path)
            else:
                self._check_statement(statement.body, loop_scope, source_path)
            condition_type = self._infer_expression(statement.condition, loop_scope, source_path)
            if condition_type != named("bool") and condition_type.kind != "unknown":
                self._diagnose("do-while condition must be bool", source_path)
            return

        if isinstance(statement, BreakStatement):
            if statement.label is not None:
                if scope.lookup_label(statement.label) is None:
                    self._diagnose(f"unknown loop label '{statement.label}'", source_path)
            elif not self._has_enclosing_loop(scope):
                self._diagnose("break outside loop", source_path)
            return

        if isinstance(statement, ContinueStatement):
            if statement.label is not None:
                if scope.lookup_label(statement.label) is None:
                    self._diagnose(f"unknown loop label '{statement.label}'", source_path)
            elif not self._has_enclosing_loop(scope):
                self._diagnose("continue outside loop", source_path)
            return

        if isinstance(statement, ReturnStatement):
            function_scope = self._find_enclosing_function(scope)
            if function_scope is None:
                self._diagnose("return outside function", source_path)
                return
            return_symbol = function_scope.symbols.get("__return_type")
            expected = return_symbol.resolved_type if return_symbol is not None else named("void")
            if statement.value is None:
                if expected.name != "void":
                    self._diagnose(f"return value required; expected '{expected}'", source_path)
            else:
                actual = self._infer_expression(statement.value, scope, source_path)
                if expected.name == "void":
                    self._diagnose(f"void function cannot return '{actual}'", source_path)
                elif not are_compatible(expected, actual):
                    self._diagnose(
                        f"return type mismatch: expected '{expected}', got '{actual}'",
                        source_path,
                    )
            return

        if isinstance(statement, ExpressionStatement):
            self._infer_expression(statement.expression, scope, source_path)
            return

        if isinstance(statement, BlockStatement):
            self._check_block(statement, Scope(parent=scope), source_path)

    def _check_block(self, block: BlockStatement, scope: Scope, source_path: str) -> None:
        terminated = False
        for statement in block.statements:
            if terminated:
                self._diagnose("unreachable statement", source_path)
                continue
            self._check_statement(statement, scope, source_path)
            if isinstance(statement, (ReturnStatement, BreakStatement, ContinueStatement)):
                terminated = True

    def _collect_class_methods(
        self,
        class_node: ClassStatement,
        scope: Scope,
        source_path: str,
        seen: set[str] | None = None,
    ) -> dict[str, tuple[SemanticType, SemanticType, str]]:
        """Collect methods from a class and its base classes (name -> params, return, visibility)."""
        if seen is None:
            seen = set()
        class_name = str(class_node.name)
        if class_name in seen:
            return {}
        seen.add(class_name)
        methods: dict[str, tuple[SemanticType, SemanticType, str]] = {}
        for base_path, _ in class_node.bases:
            base_symbol = scope.lookup("::".join(base_path.parts))
            if isinstance(base_symbol.node if base_symbol is not None else None, ClassStatement):
                for name, signature in self._collect_class_methods(base_symbol.node, scope, source_path, seen).items():
                    methods.setdefault(name, signature)
        for member in class_node.body.statements:
            if isinstance(member, DeclareFunctionStatement):
                params = tuple(
                    self._resolve_ast_type(param.type, scope, source_path)
                    for param in member.parameters.positional
                ) + tuple(
                    self._resolve_ast_type(param.type, scope, source_path)
                    for param in member.parameters.default
                )
                return_type = (
                    self._resolve_ast_type(member.return_type, scope, source_path)
                    if member.return_type is not None
                    else named("void")
                )
                methods[member.name] = (
                    SemanticType("function", arguments=params + (return_type,)),
                    return_type,
                    getattr(member, "visibility", "pub"),
                )
        return methods

    def _check_inheritance_cycle(
        self,
        class_node: ClassStatement,
        scope: Scope,
        source_path: str,
        stack: list[str] | None = None,
        visiting: set[str] | None = None,
    ) -> None:
        if stack is None:
            stack = []
        if visiting is None:
            visiting = set()
        name = str(class_node.name)
        if name in visiting:
            self._diagnose(f"cyclic inheritance involving '{name}'", source_path)
            return
        if name in stack:
            return
        visiting.add(name)
        stack.append(name)
        for base_path, _ in class_node.bases:
            base_symbol = scope.lookup("::".join(base_path.parts))
            if isinstance(base_symbol.node if base_symbol is not None else None, ClassStatement):
                self._check_inheritance_cycle(base_symbol.node, scope, source_path, stack, visiting)
        stack.pop()
        visiting.discard(name)

    def _can_access_member(self, scope: Scope, owner_node, visibility: str) -> bool:
        if visibility == "pub":
            return True
        owner_scope = getattr(owner_node, "_semantic_scope", None)
        current: Scope | None = scope
        while current is not None:
            if owner_scope is not None and current is owner_scope:
                return True
            current = current.parent
        return False

    def _block_has_return(self, statement) -> bool:
        if isinstance(statement, ReturnStatement):
            return True
        if isinstance(statement, BlockStatement):
            return any(self._block_has_return(item) for item in statement.statements)
        if isinstance(statement, IfStatement):
            return self._block_has_return(statement.then_branch) and (
                statement.else_branch is not None and self._block_has_return(statement.else_branch)
            )
        return False

    def _has_enclosing_loop(self, scope: Scope) -> bool:
        while scope is not None:
            if scope.kind is ScopeKind.FUNCTION:
                return False
            if scope.kind is ScopeKind.LOOP:
                return True
            scope = scope.parent
        return False

    def _find_enclosing_function(self, scope: Scope) -> Scope | None:
        while scope is not None:
            if scope.kind is ScopeKind.FUNCTION:
                return scope
            scope = scope.parent
        return None
