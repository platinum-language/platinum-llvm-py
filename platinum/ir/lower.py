"""Lower the currently supported Platinum AST subset into the debug IR."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from platinum.diagnostics import Diagnostic
from platinum.ir.module import (
    BOOL,
    VOID,
    IrBlock,
    IrFunction,
    IrInstruction,
    IrModule,
    IrPhiIncoming,
    IrType,
    IrValue,
)
from platinum.ir.runtime_symbols import runtime_function_kind
from platinum.lexer import TokenKind
from platinum.parser import ast


_INTEGER_TYPES = {
    "i8",
    "i16",
    "i32",
    "i64",
    "u8",
    "u16",
    "u32",
    "u64",
    "usize",
    "isize",
}

_COMPARISON_OPERATORS = {
    ast.BinaryOperator.EQUAL,
    ast.BinaryOperator.NOT_EQUAL,
    ast.BinaryOperator.LESS,
    ast.BinaryOperator.LESS_EQUAL,
    ast.BinaryOperator.GREATER,
    ast.BinaryOperator.GREATER_EQUAL,
}

_ASSIGNMENT_BINARY_OPERATORS = {
    ast.AssignmentOperator.ADD_ASSIGN: ast.BinaryOperator.ADDITION,
    ast.AssignmentOperator.SUBTRACT_ASSIGN: ast.BinaryOperator.SUBTRACTION,
    ast.AssignmentOperator.MULTIPLY_ASSIGN: ast.BinaryOperator.MULTIPLICATION,
    ast.AssignmentOperator.DIVIDE_ASSIGN: ast.BinaryOperator.DIVISION,
    ast.AssignmentOperator.REMAINDER_ASSIGN: ast.BinaryOperator.REMAINDER,
    ast.AssignmentOperator.BITWISE_AND_ASSIGN: ast.BinaryOperator.BITWISE_AND,
    ast.AssignmentOperator.BITWISE_OR_ASSIGN: ast.BinaryOperator.BITWISE_OR,
    ast.AssignmentOperator.BITWISE_XOR_ASSIGN: ast.BinaryOperator.BITWISE_XOR,
    ast.AssignmentOperator.SHIFT_LEFT_ASSIGN: ast.BinaryOperator.SHIFT_LEFT,
    ast.AssignmentOperator.SHIFT_RIGHT_ASSIGN: ast.BinaryOperator.SHIFT_RIGHT,
    ast.AssignmentOperator.SHIFT_RIGHT_UNSIGNED_ASSIGN: ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED,
}


class IrLoweringError(ValueError):
    """Raised when an AST node is outside the implemented lowering subset."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic or Diagnostic(message, code="E2000")


@dataclass(frozen=True)
class _ExternalLinkage:
    external_name: str | None = None
    library_name: str | None = None
    library_kind: str | None = None


def _external_linkage(
    declaration: ast.DeclareFunctionStatement,
    ir_name: str,
    source_path: str,
) -> _ExternalLinkage:
    attributes = getattr(declaration, "attributes", ())
    link_attributes = [
        attribute
        for attribute in attributes
        if isinstance(attribute, ast.Attribute)
        and attribute.name.parts == ("link",)
    ]
    link_name_attributes = [
        attribute
        for attribute in attributes
        if isinstance(attribute, ast.Attribute)
        and attribute.name.parts == ("link_name",)
    ]
    if len(link_attributes) > 1 or len(link_name_attributes) > 1:
        raise _lowering_error(
            source_path,
            declaration,
            "an external function may have only one @link and one @link_name attribute",
        )
    if link_name_attributes and len(link_name_attributes[0].arguments) != 1:
        raise _lowering_error(
            source_path,
            declaration,
            "@link_name expects exactly one symbol name",
        )

    if not link_attributes and not link_name_attributes:
        is_runtime_function = runtime_function_kind(ir_name) is not None
        if declaration.type_parameters and not is_runtime_function:
            is_runtime_function = (
                runtime_function_kind(f"{ir_name}__ffi") is not None
            )
        if (
            declaration.body is None
            and not declaration.type_parameters
            and not is_runtime_function
        ):
            return _ExternalLinkage(external_name=declaration.name)
        return _ExternalLinkage()
    if declaration.body is not None:
        raise _lowering_error(
            source_path,
            declaration,
            "@link and @link_name may only be used on external function declarations",
        )
    if declaration.type_parameters:
        raise _lowering_error(
            source_path,
            declaration,
            "C ABI linked functions cannot be generic",
        )
    if runtime_function_kind(ir_name) is not None:
        raise _lowering_error(
            source_path,
            declaration,
            "built-in runtime functions cannot use @link or @link_name",
        )

    library_name: str | None = None
    library_kind: str | None = None
    if link_attributes:
        attribute = link_attributes[0]
        if len(attribute.arguments) not in (1, 2):
            raise _lowering_error(
                source_path,
                declaration,
                "@link expects a library name and an optional 'shared' or 'static' kind",
            )
        library_name = _string_attribute_argument(
            attribute.arguments[0],
            source_path,
            declaration,
            "@link library name",
        )
        if not library_name:
            raise _lowering_error(
                source_path,
                declaration,
                "@link library name cannot be empty",
            )
        library_kind = "shared"
        if len(attribute.arguments) == 2:
            library_kind = _string_attribute_argument(
                attribute.arguments[1],
                source_path,
                declaration,
                "@link library kind",
            )
            if library_kind not in ("shared", "static"):
                raise _lowering_error(
                    source_path,
                    declaration,
                    "@link library kind must be 'shared' or 'static'",
                )

    external_name = declaration.name
    if link_name_attributes:
        external_name = _string_attribute_argument(
            link_name_attributes[0].arguments[0],
            source_path,
            declaration,
            "@link_name symbol",
        )
        if not external_name:
            raise _lowering_error(
                source_path,
                declaration,
                "@link_name symbol cannot be empty",
            )
    return _ExternalLinkage(external_name, library_name, library_kind)


def _string_attribute_argument(
    expression: ast.Expression,
    source_path: str,
    declaration: ast.DeclareFunctionStatement,
    description: str,
) -> str:
    if (
        not isinstance(expression, ast.LiteralExpression)
        or expression.token.kind != TokenKind.STRING
        or not isinstance(expression.token.value, str)
    ):
        raise _lowering_error(
            source_path,
            declaration,
            f"{description} must be a string literal",
        )
    return expression.token.value


@dataclass(frozen=True)
class _FunctionSignature:
    declaration: ast.DeclareFunctionStatement
    ir_name: str
    parameters: tuple[ast.PositionalArgument | ast.DefaultArgument, ...]
    parameter_types: tuple[IrType, ...]
    return_type: IrType
    minimum_arguments: int
    module_id: str = ""
    source_path: str = "<unknown>"
    type_parameters: tuple[str, ...] = ()
    type_substitutions: tuple[tuple[str, IrType], ...] = ()
    external_name: str | None = None
    link_library: str | None = None
    link_kind: str | None = None
    has_receiver: bool = False
    owner_type_parameters: tuple[str, ...] = ()


@dataclass
class _LocalBinding:
    type: IrType
    value: IrValue
    mutable: bool = False
    slot: bool = False


@dataclass
class _LoopContext:
    label: str | None
    break_block: IrBlock
    continue_block: IrBlock
    has_break: bool = False
    has_continue: bool = False


@dataclass(frozen=True)
class _CompositeTypeInfo:
    fields: tuple[tuple[str, IrType], ...]
    type_parameters: tuple[str, ...] = ()


@dataclass(frozen=True)
class _EnumVariantInfo:
    name: str
    tag: int
    fields: tuple[IrType, ...]
    index: int
    payload_type_name: str


@dataclass(frozen=True)
class _EnumTypeInfo:
    name: str
    variants: tuple[_EnumVariantInfo, ...]
    type_parameters: tuple[str, ...]
    has_payload: bool


def _integer_suffix(value: str) -> str | None:
    lowered = value.lower()
    for suffix in ("usize", "isize", "u64", "u32", "u16", "u8", "i64", "i32", "i16", "i8"):
        if lowered.endswith(suffix):
            return suffix
    return None


def _integer_literal_value(value: str) -> int | None:
    digits = re.sub(r"(?i)(?:usize|isize|[iu]\d+)$", "", value).replace("_", "")
    try:
        return int(digits, 0)
    except ValueError:
        try:
            return int(digits, 10)
        except ValueError:
            return None


def _ast_type_to_ir(
    type_: ast.Type | None,
    substitutions: dict[str, IrType] | None = None,
) -> IrType:
    substitutions = substitutions or {}
    if type_ is None:
        return VOID
    if isinstance(type_, ast.PointerType):
        return IrType(
            "ptr",
            arguments=(_ast_type_to_ir(type_.pointee, substitutions),),
        )
    if isinstance(type_, ast.ReferenceType):
        return IrType(
            "ptr",
            arguments=(_ast_type_to_ir(type_.referenced, substitutions),),
        )
    if isinstance(type_, ast.ArrayType):
        size = (
            _integer_literal_value(type_.size.token.value or "")
            if isinstance(type_.size, ast.LiteralExpression)
            and type_.size.token.kind is TokenKind.INTEGER
            else None
        )
        element_type = _ast_type_to_ir(type_.element, substitutions)
        if size is None:
            return IrType("ptr", arguments=(element_type,))
        return IrType(
            "array",
            arguments=(element_type,),
            size=size,
        )
    if isinstance(type_, ast.TupleType):
        return IrType(
            "struct",
            name=str(type_),
            arguments=tuple(
                _ast_type_to_ir(element, substitutions)
                for element in type_.elements
            ),
        )
    if isinstance(type_, ast.FuncType):
        params = tuple(
            _ast_type_to_ir(param, substitutions) for param in type_.params
        )
        return_type = _ast_type_to_ir(type_.return_type, substitutions)
        return IrType("func", arguments=params + (return_type,))
    if isinstance(type_, ast.UnionType):
        return IrType(
            "union",
            name=str(type_),
            arguments=tuple(
                _ast_type_to_ir(alternative, substitutions)
                for alternative in type_.alternatives
            ),
        )
    if isinstance(type_, ast.EnumSubsetType):
        return IrType("named", str(type_.enum_path))
    if isinstance(type_, ast.Type) and type_.name_path is not None:
        name = str(type_.name_path)
        if name in substitutions and not type_.arguments:
            return substitutions[name]
        return IrType(
            "named",
            name,
            tuple(
                _ast_type_to_ir(argument, substitutions)
                for argument in type_.arguments
            ),
        )
    return IrType("named", str(type_))


def _same_ir_type_name(left: str, right: str) -> bool:
    return left == right or {left, right} in (
        {"List", "std::collections::List"},
        {"Map", "std::collections::Map"},
    )


def _same_ir_type(left: IrType, right: IrType) -> bool:
    same_name = _same_ir_type_name(left.name, right.name)
    return (
        left.kind == right.kind
        and same_name
        and left.size == right.size
        and len(left.arguments) == len(right.arguments)
        and all(
            _same_ir_type(left_argument, right_argument)
            for left_argument, right_argument in zip(
                left.arguments,
                right.arguments,
            )
        )
    )


def _collect_composite_types(
    statements: list[ast.Statement],
) -> dict[str, _CompositeTypeInfo]:
    composite_types: dict[str, _CompositeTypeInfo] = {}
    for statement in statements:
        if isinstance(statement, ast.StructStatement):
            composite_types[statement.name] = _CompositeTypeInfo(
                tuple(
                    (field.name, _ast_type_to_ir(field.type))
                    for field in statement.fields
                )
            )
        elif isinstance(statement, ast.ClassStatement):
            fields = tuple(
                (member.name, _ast_type_to_ir(member.var_type))
                for member in statement.body.statements
                if isinstance(member, ast.VariableDeclarationStatement)
                and member.var_type is not None
            )
            composite_types[statement.name] = _CompositeTypeInfo(
                fields,
                statement.type_parameters,
            )
    return composite_types


def _integer_constant(expression: ast.Expression) -> int | None:
    if isinstance(expression, ast.LiteralExpression):
        if expression.token.kind is TokenKind.INTEGER:
            return _integer_literal_value(expression.token.value or "")
        return None
    if isinstance(expression, ast.UnaryExpression):
        value = _integer_constant(expression.operand)
        if value is None:
            return None
        operator = str(expression.operator)
        if operator == "+":
            return value
        if operator == "-":
            return -value
        if operator == "~":
            return ~value
        return None
    if isinstance(expression, ast.BinaryExpression):
        left = _integer_constant(expression.left)
        right = _integer_constant(expression.right)
        if left is None or right is None:
            return None
        operator = str(expression.operator)
        operations = {
            "+": lambda: left + right,
            "-": lambda: left - right,
            "*": lambda: left * right,
            "&": lambda: left & right,
            "|": lambda: left | right,
            "^": lambda: left ^ right,
            "<<": lambda: left << right,
            ">>": lambda: left >> right,
        }
        operation = operations.get(operator)
        if operation is None:
            return None
        try:
            return operation()
        except ValueError:
            return None
    return None


def _collect_enum_types(
    statements: list[ast.Statement],
    source_path: str,
) -> dict[str, _EnumTypeInfo]:
    enum_types: dict[str, _EnumTypeInfo] = {}
    for statement in statements:
        if not isinstance(statement, ast.EnumStatement):
            continue
        variants = []
        next_tag = 0
        for index, variant in enumerate(statement.variants):
            tag = next_tag
            if variant.value is not None:
                explicit_tag = _integer_constant(variant.value)
                if explicit_tag is None:
                    raise _lowering_error(
                        source_path,
                        variant.value,
                        "enum discriminants must be integer constant expressions "
                        "for IR lowering",
                    )
                tag = explicit_tag
            next_tag = tag + 1
            variants.append(
                _EnumVariantInfo(
                    variant.name,
                    tag,
                    tuple(_ast_type_to_ir(field) for field in variant.fields),
                    index,
                    f"{statement.name}::{variant.name}",
                )
            )
        enum_types[statement.name] = _EnumTypeInfo(
            statement.name,
            tuple(variants),
            tuple(getattr(statement, "type_parameters", ())),
            any(variant.fields for variant in variants),
        )
    return enum_types


def _register_enum_ir_types(
    module: IrModule,
    enum_types: dict[str, _EnumTypeInfo],
) -> None:
    for enum_type in enum_types.values():
        if not enum_type.has_payload:
            module.types[enum_type.name] = IrType("enum", enum_type.name)
            continue
        payload_types = []
        for variant in enum_type.variants:
            payload_type = IrType(
                "struct",
                variant.payload_type_name,
                variant.fields,
            )
            module.types[variant.payload_type_name] = payload_type
            payload_types.append(payload_type)
        module.types[enum_type.name] = IrType(
            "struct",
            enum_type.name,
            (IrType("named", "i32"), *payload_types),
        )


def _make_method_signature(
    owner: ast.ClassStatement,
    declaration: ast.DeclareFunctionStatement,
    ir_name: str,
    module_id: str,
    source_path: str,
    module_type_substitutions: dict[str, IrType] | None = None,
) -> _FunctionSignature:
    parameters = tuple(
        declaration.parameters.positional + declaration.parameters.default
    )
    explicit_receiver = bool(
        declaration.parameters.positional
        and declaration.parameters.positional[0].name == "self"
    )
    if "self" in owner.type_parameters or "self" in declaration.type_parameters:
        raise _lowering_error(
            source_path,
            declaration,
            "type parameter 'self' conflicts with method receiver",
        )
    if not explicit_receiver:
        if any(parameter.name == "self" for parameter in parameters):
            raise _lowering_error(
                source_path,
                declaration,
                "duplicate parameter 'self'",
            )
        receiver_type = ast.Type(
            ast.NamePath((owner.name,)),
            tuple(
                ast.Type(ast.NamePath((name,)))
                for name in owner.type_parameters
            ),
        )
        parameters = (ast.PositionalArgument("self", receiver_type), *parameters)
    type_parameters = tuple(
        dict.fromkeys(owner.type_parameters + declaration.type_parameters)
    )
    type_substitutions = {
        name: type_
        for name, type_ in (module_type_substitutions or {}).items()
        if name not in type_parameters
    }
    linkage = _external_linkage(declaration, ir_name, source_path)
    return _FunctionSignature(
        declaration=declaration,
        ir_name=ir_name,
        parameters=parameters,
        parameter_types=tuple(
            _ast_type_to_ir(parameter.type, type_substitutions)
            for parameter in parameters
        ),
        return_type=_ast_type_to_ir(declaration.return_type, type_substitutions),
        minimum_arguments=(
            len(declaration.parameters.positional) - int(explicit_receiver)
        ),
        module_id=module_id,
        source_path=source_path,
        type_parameters=type_parameters,
        type_substitutions=tuple(type_substitutions.items()),
        external_name=linkage.external_name,
        link_library=linkage.library_name,
        link_kind=linkage.library_kind,
        has_receiver=True,
        owner_type_parameters=tuple(owner.type_parameters),
    )


def lower_module(module: ast.ModuleStatement, module_name: str | None = None) -> IrModule:
    """Lower functions, local values, expressions, and control flow to debug IR.

    Unsupported executable constructs raise ``IrLoweringError`` rather than
    being silently omitted.
    """

    inferred_name = Path(module.source_path).stem if module.source_path else "module"
    if inferred_name.startswith("<") and inferred_name.endswith(">"):
        inferred_name = "module"
    result = IrModule(module_name or inferred_name or "module", module.source_path)
    declarations = [
        statement
        for statement in module.statements.statements
        if isinstance(statement, ast.DeclareFunctionStatement)
    ]
    composite_types = _collect_composite_types(module.statements.statements)
    enum_types = _collect_enum_types(
        module.statements.statements,
        module.source_path,
    )

    for statement in module.statements.statements:
        if isinstance(statement, ast.StructStatement):
            result.types[statement.name] = IrType(
                "struct",
                statement.name,
                tuple(_ast_type_to_ir(field.type) for field in statement.fields),
            )
        elif isinstance(statement, ast.ClassStatement):
            class_fields = tuple(
                _ast_type_to_ir(member.var_type)
                for member in statement.body.statements
                if isinstance(member, ast.VariableDeclarationStatement)
                and member.var_type is not None
            )
            result.types[statement.name] = IrType("struct", statement.name, class_fields)
        elif isinstance(statement, ast.EnumStatement):
            continue
        elif isinstance(statement, ast.InterfaceStatement):
            result.types[statement.name] = IrType("struct", statement.name)
        elif isinstance(statement, ast.TypeAliasStatement):
            result.types[statement.name] = _ast_type_to_ir(statement.aliased_type)
        elif isinstance(statement, (ast.DeclareFunctionStatement, ast.MacroDeclarationStatement)):
            continue
        else:
            raise _lowering_error(
                module.source_path,
                statement,
                f"module-level {type(statement).__name__} is not supported by IR lowering",
            )
    _register_enum_ir_types(result, enum_types)

    signatures: dict[str, _FunctionSignature] = {}
    for declaration in declarations:
        if declaration.name in signatures:
            raise _lowering_error(
                module.source_path,
                declaration,
                f"duplicate function '{declaration.name}'",
            )
        parameters = tuple(declaration.parameters.positional + declaration.parameters.default)
        parameter_types = tuple(
            _ast_type_to_ir(parameter.type) for parameter in parameters
        )
        return_type = _ast_type_to_ir(declaration.return_type)
        linkage = _external_linkage(
            declaration,
            declaration.name,
            module.source_path,
        )
        signatures[declaration.name] = _FunctionSignature(
            declaration=declaration,
            ir_name=declaration.name,
            parameters=parameters,
            parameter_types=parameter_types,
            return_type=return_type,
            minimum_arguments=len(declaration.parameters.positional),
            source_path=module.source_path,
            type_parameters=tuple(declaration.type_parameters),
            external_name=linkage.external_name,
            link_library=linkage.library_name,
            link_kind=linkage.library_kind,
        )
    methods: list[_FunctionSignature] = []
    for owner in (
        statement
        for statement in module.statements.statements
        if isinstance(statement, ast.ClassStatement)
    ):
        for declaration in owner.body.statements:
            if not isinstance(declaration, ast.DeclareFunctionStatement):
                continue
            signature_name = f"{owner.name}::{declaration.name}"
            if signature_name in signatures:
                raise _lowering_error(
                    module.source_path,
                    declaration,
                    f"duplicate method '{declaration.name}' in '{owner.name}'",
                )
            signature = _make_method_signature(
                owner,
                declaration,
                signature_name,
                "",
                module.source_path,
            )
            signatures[signature_name] = signature
            methods.append(signature)

    generic_specializer = _GenericSpecializer(
        result,
        {"": signatures},
        {"": composite_types},
        {"": enum_types},
        methods,
    )
    module_functions = [
        signatures[declaration.name] for declaration in declarations
    ] + methods
    for signature in module_functions:
        declaration = signature.declaration
        if signature.type_parameters:
            continue
        parameter_values = [
            IrValue(type_, f"%{parameter.name}")
            for parameter, type_ in zip(signature.parameters, signature.parameter_types)
        ]
        function = IrFunction(
            signature.ir_name,
            parameter_values,
            signature.return_type,
            [IrBlock("entry")] if declaration.body is not None else [],
            external_name=signature.external_name,
            link_library=signature.link_library,
            link_kind=signature.link_kind,
        )
        if declaration.body is None:
            result.add_function(function)
            continue
        body_lowerer = _FunctionLowerer(
            module.source_path,
            signature,
            signatures,
            function,
            generic_specializer=generic_specializer,
            composite_types=composite_types,
            enum_types=enum_types,
        )
        body_lowerer.lower_function_body(declaration.body)
        result.add_function(function)

    return result


def lower_project(project, module_name: str | None = None) -> IrModule:
    """Lower a semantically valid project with imported direct function calls.

    Project functions use module-qualified IR names except for declarations in
    the entry module. Generic functions are emitted for each concrete call type.
    """
    if not project.ok:
        raise IrLoweringError("cannot lower a project with semantic errors")
    entry_module = project.modules.get(project.entry)
    if entry_module is None or entry_module.node is None:
        raise IrLoweringError(f"project entry module '{project.entry}' was not loaded")

    result = IrModule(
        module_name or Path(entry_module.path).stem or "project",
        str(entry_module.path),
    )
    module_signatures: dict[str, dict[str, _FunctionSignature]] = {}
    module_declarations: dict[str, list[ast.DeclareFunctionStatement]] = {}
    module_methods: dict[str, list[_FunctionSignature]] = {}
    module_class_types: dict[str, dict[str, IrType]] = {}
    module_struct_types: dict[str, dict[str, IrType]] = {}
    for module_id, loaded_module in project.modules.items():
        if loaded_module.node is None:
            continue
        module_class_types[module_id] = {
            statement.name: IrType(
                "named",
                statement.name
                if module_id == project.entry
                else f"{module_id}::{statement.name}",
            )
            for statement in loaded_module.node.statements.statements
            if isinstance(statement, ast.ClassStatement)
            and not statement.type_parameters
        }
        module_struct_types[module_id] = {
            statement.name: IrType(
                "named",
                statement.name
                if module_id == project.entry
                else f"{module_id}::{statement.name}",
            )
            for statement in loaded_module.node.statements.statements
            if isinstance(statement, ast.StructStatement)
        }

    module_enum_types = {
        module_id: _collect_enum_types(
            loaded_module.node.statements.statements,
            loaded_module.node.source_path,
        )
        for module_id, loaded_module in project.modules.items()
        if loaded_module.node is not None
    }
    for module_id, enum_types in module_enum_types.items():
        for name, enum_type in list(enum_types.items()):
            type_name = (
                name
                if module_id == project.entry
                else f"{module_id}::{name}"
            )
            qualified = _EnumTypeInfo(
                type_name,
                enum_type.variants,
                enum_type.type_parameters,
                enum_type.has_payload,
            )
            enum_types[name] = qualified
            enum_types[f"{module_id}::{name}"] = qualified

    module_type_substitutions: dict[str, dict[str, IrType]] = {}
    for module_id, loaded_module in project.modules.items():
        if loaded_module.node is None:
            continue
        substitutions = dict(module_class_types[module_id])
        substitutions.update(module_struct_types[module_id])
        for enum_name, enum_type in module_enum_types[module_id].items():
            substitutions[enum_name] = IrType("named", enum_type.name)
        for imp in loaded_module.node.imports:
            target_id = "::".join(imp.module_path.parts)
            target_module = project.modules.get(target_id)
            if target_module is None:
                continue
            target_types = module_class_types.get(target_id, {})
            if imp.names:
                for imported_name in imp.names:
                    export = target_module.exports.get(imported_name)
                    if export is None:
                        continue
                    bound_name = imp.aliases.get(imported_name, imported_name)
                    if isinstance(export.node, ast.ClassStatement):
                        class_type = target_types.get(export.node.name)
                        if class_type is not None:
                            substitutions[bound_name] = class_type
                    elif isinstance(export.node, ast.StructStatement):
                        struct_type = module_struct_types.get(target_id, {}).get(
                            export.node.name
                        )
                        if struct_type is not None:
                            substitutions[bound_name] = struct_type
                    elif isinstance(export.node, ast.EnumStatement):
                        enum_type = module_enum_types.get(target_id, {}).get(
                            imported_name
                        )
                        if enum_type is not None:
                            module_enum_types[module_id][bound_name] = enum_type
                            substitutions[bound_name] = IrType(
                                "named",
                                enum_type.name,
                            )
            else:
                alias = imp.alias or imp.module_path.parts[-1]
                for name, class_type in target_types.items():
                    export = target_module.exports.get(name)
                    if export is not None and isinstance(export.node, ast.ClassStatement):
                        substitutions[f"{alias}::{name}"] = class_type
                        substitutions[f"{target_id}::{name}"] = class_type
                for name, struct_type in module_struct_types.get(
                    target_id,
                    {},
                ).items():
                    export = target_module.exports.get(name)
                    if export is not None and isinstance(
                        export.node,
                        ast.StructStatement,
                    ):
                        substitutions[f"{alias}::{name}"] = struct_type
                        substitutions[f"{target_id}::{name}"] = struct_type
                for name, enum_type in module_enum_types.get(
                    target_id,
                    {},
                ).items():
                    export = target_module.exports.get(name)
                    if export is not None and isinstance(
                        export.node,
                        ast.EnumStatement,
                    ):
                        key = f"{alias}::{name}"
                        module_enum_types[module_id][key] = enum_type
                        module_enum_types[module_id][f"{target_id}::{name}"] = enum_type
                        substitutions[key] = IrType("named", enum_type.name)
                        substitutions[f"{target_id}::{name}"] = IrType(
                            "named",
                            enum_type.name,
                        )
        module_type_substitutions[module_id] = substitutions

    module_composite_types = {
        module_id: _collect_composite_types(
            loaded_module.node.statements.statements
        )
        for module_id, loaded_module in project.modules.items()
        if loaded_module.node is not None
    }
    class_composites: dict[str, _CompositeTypeInfo] = {}
    struct_composites: dict[str, _CompositeTypeInfo] = {}
    for module_id, composites in module_composite_types.items():
        for name, composite in list(composites.items()):
            substitutions = {
                key: value
                for key, value in module_type_substitutions[module_id].items()
                if key not in composite.type_parameters
            }
            normalized = _CompositeTypeInfo(
                tuple(
                    (field, _substitute_ir_type(type_, substitutions))
                    for field, type_ in composite.fields
                ),
                composite.type_parameters,
            )
            composites[name] = normalized
            class_type = module_class_types[module_id].get(name)
            if class_type is not None:
                class_composites[class_type.name] = normalized
            struct_type = module_struct_types[module_id].get(name)
            if struct_type is not None:
                composites[struct_type.name] = normalized
                struct_composites[struct_type.name] = normalized
    for module_id, substitutions in module_type_substitutions.items():
        composites = module_composite_types[module_id]
        for name, type_ in substitutions.items():
            composite = class_composites.get(type_.name)
            if composite is None:
                composite = struct_composites.get(type_.name)
            if composite is not None:
                composites[name] = composite
                composites[type_.name] = composite

    for module_id, loaded_module in project.modules.items():
        if loaded_module.node is None:
            raise IrLoweringError(f"module '{module_id}' has no parsed AST")
        statements = loaded_module.node.statements.statements
        allowed_top_level = (
            ast.DeclareFunctionStatement,
            ast.StructStatement,
            ast.ClassStatement,
            ast.EnumStatement,
            ast.InterfaceStatement,
            ast.TypeAliasStatement,
            ast.MacroDeclarationStatement,
        )
        for statement in statements:
            if not isinstance(statement, allowed_top_level):
                raise _lowering_error(
                    loaded_module.node.source_path,
                    statement,
                    f"module-level {type(statement).__name__} is not supported by IR lowering",
                )
        declarations = [
            statement
            for statement in statements
            if isinstance(statement, ast.DeclareFunctionStatement)
        ]
        module_declarations[module_id] = declarations
        signatures: dict[str, _FunctionSignature] = {}
        for declaration in declarations:
            if declaration.name in signatures:
                raise _lowering_error(
                    loaded_module.node.source_path,
                    declaration,
                    f"duplicate function '{declaration.name}'",
                )
            ir_name = (
                declaration.name
                if module_id == project.entry
                else f"{module_id}::{declaration.name}"
            )
            parameters = tuple(
                declaration.parameters.positional
                + declaration.parameters.default
            )
            type_substitutions = {
                name: type_
                for name, type_ in module_type_substitutions[module_id].items()
                if name not in declaration.type_parameters
            }
            parameter_types = tuple(
                _ast_type_to_ir(parameter.type, type_substitutions)
                for parameter in parameters
            )
            return_type = _ast_type_to_ir(
                declaration.return_type,
                type_substitutions,
            )
            linkage = _external_linkage(
                declaration,
                ir_name,
                loaded_module.node.source_path,
            )
            signature = _FunctionSignature(
                declaration=declaration,
                ir_name=ir_name,
                parameters=parameters,
                parameter_types=parameter_types,
                return_type=return_type,
                minimum_arguments=len(declaration.parameters.positional),
                module_id=module_id,
                source_path=loaded_module.node.source_path,
                type_parameters=tuple(declaration.type_parameters),
                type_substitutions=tuple(type_substitutions.items()),
                external_name=linkage.external_name,
                link_library=linkage.library_name,
                link_kind=linkage.library_kind,
            )
            signatures[declaration.name] = signature
            signatures[f"{module_id}::{declaration.name}"] = signature
        methods: list[_FunctionSignature] = []
        for class_declaration in (
            statement
            for statement in statements
            if isinstance(statement, ast.ClassStatement)
        ):
            for declaration in class_declaration.body.statements:
                if not isinstance(declaration, ast.DeclareFunctionStatement):
                    continue
                ir_name = f"{class_declaration.name}::{declaration.name}"
                if module_id != project.entry:
                    ir_name = f"{module_id}::{ir_name}"
                signature = _make_method_signature(
                    class_declaration,
                    declaration,
                    ir_name,
                    module_id,
                    loaded_module.node.source_path,
                    module_type_substitutions[module_id],
                )
                signatures[
                    f"{class_declaration.name}::{declaration.name}"
                ] = signature
                signatures[
                    f"{module_id}::{class_declaration.name}::{declaration.name}"
                ] = signature
                methods.append(signature)
        module_methods[module_id] = methods
        module_signatures[module_id] = signatures

    for module_id, loaded_module in project.modules.items():
        if loaded_module.node is None:
            continue
        signatures = module_signatures[module_id]
        for imp in loaded_module.node.imports:
            target_id = "::".join(imp.module_path.parts)
            target_module = project.modules.get(target_id)
            if target_module is None or target_module.node is None:
                continue
            target_signatures = module_signatures[target_id]
            if imp.names:
                for imported_name in imp.names:
                    export = target_module.exports.get(imported_name)
                    if export is None:
                        continue
                    bound_name = imp.aliases.get(imported_name, imported_name)
                    if isinstance(export.node, ast.DeclareFunctionStatement):
                        signature = target_signatures.get(imported_name)
                        if signature is not None:
                            signatures[bound_name] = signature
                    elif isinstance(export.node, ast.ClassStatement):
                        for method in export.node.body.statements:
                            if (
                                not isinstance(method, ast.DeclareFunctionStatement)
                                or getattr(method, "visibility", "pub") != "pub"
                            ):
                                continue
                            signature = target_signatures.get(
                                f"{export.node.name}::{method.name}"
                            )
                            if signature is not None:
                                signatures[
                                    f"{export.node.name}::{method.name}"
                                ] = signature
                                signatures[
                                    f"{bound_name}::{method.name}"
                                ] = signature
                continue

            alias = imp.alias or imp.module_path.parts[-1]
            for declaration in module_declarations[target_id]:
                if getattr(declaration, "visibility", "pub") != "pub":
                    continue
                signature = target_signatures[declaration.name]
                signatures[f"{alias}::{declaration.name}"] = signature
                signatures[
                    f"{target_id}::{declaration.name}"
                ] = signature
            for class_declaration in (
                statement
                for statement in target_module.node.statements.statements
                if isinstance(statement, ast.ClassStatement)
                and getattr(statement, "visibility", "pub") == "pub"
            ):
                for method in class_declaration.body.statements:
                    if (
                        not isinstance(method, ast.DeclareFunctionStatement)
                        or getattr(method, "visibility", "pub") != "pub"
                    ):
                        continue
                    signature = target_signatures.get(
                        f"{class_declaration.name}::{method.name}"
                    )
                    if signature is not None:
                        signatures[
                            f"{class_declaration.name}::{method.name}"
                        ] = signature
                        signatures[
                            f"{alias}::{class_declaration.name}::{method.name}"
                        ] = signature
                        signatures[
                            f"{target_id}::{class_declaration.name}::{method.name}"
                        ] = signature

    generic_specializer = _GenericSpecializer(
        result,
        module_signatures,
        module_composite_types,
        module_enum_types,
        [
            signature
            for signatures in module_methods.values()
            for signature in signatures
        ],
    )

    entry_type_substitutions = module_type_substitutions[project.entry]
    for statement in entry_module.node.statements.statements:
        if isinstance(statement, ast.StructStatement):
            result.types[statement.name] = IrType(
                "struct",
                statement.name,
                tuple(
                    _ast_type_to_ir(field.type, entry_type_substitutions)
                    for field in statement.fields
                ),
            )
        elif isinstance(statement, ast.ClassStatement):
            class_substitutions = {
                name: type_
                for name, type_ in entry_type_substitutions.items()
                if name not in statement.type_parameters
            }
            class_fields = tuple(
                _ast_type_to_ir(member.var_type, class_substitutions)
                for member in statement.body.statements
                if isinstance(member, ast.VariableDeclarationStatement)
                and member.var_type is not None
            )
            result.types[statement.name] = IrType(
                "struct",
                statement.name,
                class_fields,
            )
        elif isinstance(statement, ast.EnumStatement):
            continue
        elif isinstance(statement, ast.InterfaceStatement):
            result.types[statement.name] = IrType("struct", statement.name)
        elif isinstance(statement, ast.TypeAliasStatement):
            result.types[statement.name] = _ast_type_to_ir(
                statement.aliased_type,
                entry_type_substitutions,
            )
        elif isinstance(
            statement,
            (ast.DeclareFunctionStatement, ast.MacroDeclarationStatement),
        ):
            continue
        else:
            raise _lowering_error(
                entry_module.node.source_path,
                statement,
                f"module-level {type(statement).__name__} is not supported by IR lowering",
            )
    for module_id, class_types in module_class_types.items():
        if module_id == project.entry:
            continue
        for name, class_type in class_types.items():
            composite = module_composite_types[module_id][name]
            result.types[class_type.name] = IrType(
                "struct",
                class_type.name,
                tuple(type_ for _, type_ in composite.fields),
            )
    for module_id, struct_types in module_struct_types.items():
        if module_id == project.entry:
            continue
        for name, struct_type in struct_types.items():
            composite = module_composite_types[module_id][name]
            result.types[struct_type.name] = IrType(
                "struct",
                struct_type.name,
                tuple(type_ for _, type_ in composite.fields),
            )
    for imp in entry_module.node.imports:
        if not imp.names:
            continue
        target_id = "::".join(imp.module_path.parts)
        target_module = project.modules.get(target_id)
        if target_module is None:
            continue
        for imported_name in imp.names:
            export = target_module.exports.get(imported_name)
            if export is None or not isinstance(
                export.node,
                ast.TypeAliasStatement,
            ):
                continue
            bound_name = imp.aliases.get(imported_name, imported_name)
            result.types[bound_name] = _ast_type_to_ir(
                export.node.aliased_type,
                module_type_substitutions[target_id],
            )
    project_enum_types: dict[str, _EnumTypeInfo] = {}
    for enum_types in module_enum_types.values():
        for enum_type in enum_types.values():
            project_enum_types[enum_type.name] = enum_type
    _register_enum_ir_types(result, project_enum_types)

    for module_id, declarations in module_declarations.items():
        loaded_module = project.modules[module_id]
        signatures = module_signatures[module_id]
        module_functions = [
            signatures[declaration.name] for declaration in declarations
        ] + module_methods[module_id]
        for signature in module_functions:
            declaration = signature.declaration
            if signature.type_parameters:
                continue
            parameter_values = [
                IrValue(type_, f"%{parameter.name}")
                for parameter, type_ in zip(
                    signature.parameters,
                    signature.parameter_types,
                )
            ]
            function = IrFunction(
                signature.ir_name,
                parameter_values,
                signature.return_type,
                [IrBlock("entry")] if declaration.body is not None else [],
                external_name=signature.external_name,
                link_library=signature.link_library,
                link_kind=signature.link_kind,
            )
            if declaration.body is not None:
                body_lowerer = _FunctionLowerer(
                    loaded_module.node.source_path,
                    signature,
                    signatures,
                    function,
                    generic_specializer=generic_specializer,
                    composite_types=module_composite_types.get(module_id, {}),
                    enum_types=module_enum_types.get(module_id, {}),
                )
                body_lowerer.lower_function_body(declaration.body)
            result.add_function(function)

    return result


def _lowering_error(source_path: str, node: object, message: str) -> IrLoweringError:
    line = getattr(node, "line", 0)
    column = getattr(node, "column", 0)
    location = source_path or "<unknown>"
    if line:
        location += f":{line}"
        if column:
            location += f":{column}"
    diagnostic = Diagnostic(
        message,
        source_path=source_path or "<unknown>",
        line=line or None,
        column=column or None,
        end_line=getattr(node, "end_line", None) or line or None,
        end_column=getattr(node, "end_column", None) or column or None,
        code="E2000",
    )
    return IrLoweringError(f"{location}: {message}", diagnostic=diagnostic)


class _FunctionLowerer:
    def __init__(
        self,
        source_path: str,
        signature: _FunctionSignature,
        signatures: dict[str, _FunctionSignature],
        function: IrFunction,
        generic_specializer: "_GenericSpecializer | None" = None,
        composite_types: dict[str, _CompositeTypeInfo] | None = None,
        enum_types: dict[str, _EnumTypeInfo] | None = None,
    ) -> None:
        self.source_path = source_path
        self.signature = signature
        self.signatures = signatures
        self.function = function
        self.generic_specializer = generic_specializer
        self.composite_types = composite_types or {}
        self.enum_types = enum_types or {}
        self.type_substitutions = dict(signature.type_substitutions)
        self.block = function.entry
        self.next_value = 0
        self.next_block = 0
        self.next_lambda = 0
        parameter_scope: dict[str, _LocalBinding] = {}
        for parameter, value in zip(signature.parameters, function.params):
            if value.type.kind == "array":
                slot = self._emit(
                    "alloca",
                    result_type=IrType("ptr", arguments=(value.type,)),
                )
                assert slot is not None
                self._emit("store", [value, slot])
                parameter_scope[parameter.name] = _LocalBinding(
                    value.type,
                    slot,
                    slot=True,
                )
            else:
                parameter_scope[parameter.name] = _LocalBinding(value.type, value)
        self.scopes: list[dict[str, _LocalBinding]] = [parameter_scope]
        self.loop_stack: list[_LoopContext] = []

    def lower_function_body(self, body: ast.Statement) -> None:
        if not isinstance(body, ast.BlockStatement):
            raise _lowering_error(
                self.source_path,
                body,
                "function body must be a block",
            )
        terminated = self._lower_block(body, create_scope=False)
        if not terminated:
            if self.signature.return_type == VOID:
                self.block.instructions.append(IrInstruction("ret"))
            else:
                raise _lowering_error(
                    self.source_path,
                    body,
                    f"non-void function '{self.signature.declaration.name}' can fall through without returning",
                )

    def _new_value(self, type_: IrType) -> IrValue:
        value = IrValue(type_, f"%v{self.next_value}")
        self.next_value += 1
        return value

    def _emit(
        self,
        op: str,
        operands: list[IrValue | str] | None = None,
        result_type: IrType | None = None,
        aux: str = "",
    ) -> IrValue | None:
        result = self._new_value(result_type) if result_type is not None else None
        self.block.instructions.append(IrInstruction(op, operands or [], result, aux))
        return result

    def _new_block(self, prefix: str) -> IrBlock:
        block = IrBlock(f"{prefix}.{self.next_block}")
        self.next_block += 1
        self.function.blocks.append(block)
        return block

    @staticmethod
    def _is_terminated(block: IrBlock) -> bool:
        return bool(
            block.instructions
            and block.instructions[-1].op in ("ret", "br", "cond_br")
        )

    def _branch(self, target: IrBlock) -> None:
        if self._is_terminated(self.block):
            raise _lowering_error(
                self.source_path,
                self.signature.declaration,
                f"basic block '{self.block.name}' already has a terminator",
            )
        self.block.instructions.append(IrInstruction("br", [target.name]))

    def _conditional_branch(
        self,
        condition: IrValue,
        true_block: IrBlock,
        false_block: IrBlock,
        node: object,
    ) -> None:
        if condition.type != BOOL:
            raise _lowering_error(
                self.source_path,
                node,
                f"branch condition must be bool, got '{condition.type}'",
            )
        if self._is_terminated(self.block):
            raise _lowering_error(
                self.source_path,
                node,
                f"basic block '{self.block.name}' already has a terminator",
            )
        self.block.instructions.append(
            IrInstruction("cond_br", [condition, true_block.name, false_block.name])
        )

    def _binding(self, name: str) -> tuple[int, _LocalBinding] | None:
        for index in range(len(self.scopes) - 1, -1, -1):
            binding = self.scopes[index].get(name)
            if binding is not None:
                return index, binding
        return None

    def _read_binding(self, binding: _LocalBinding) -> IrValue:
        if not binding.slot:
            return binding.value
        value = self._emit("load", [binding.value], binding.type)
        assert value is not None
        return value

    def _store_binding(self, binding: _LocalBinding, value: IrValue) -> None:
        if binding.slot:
            self._emit("store", [value, binding.value])
            return
        binding.value = value

    def _resolve_alias(
        self,
        type_: IrType,
        node: object,
        resolving: tuple[str, ...] = (),
    ) -> IrType:
        if (
            self.generic_specializer is not None
            and type_.kind == "named"
            and not type_.arguments
        ):
            declaration = self.generic_specializer.module.types.get(type_.name)
            if declaration is not None and not (
                declaration.kind in ("struct", "enum")
                and declaration.name == type_.name
            ):
                if type_.name in resolving:
                    cycle = " -> ".join((*resolving, type_.name))
                    raise _lowering_error(
                        self.source_path,
                        node,
                        f"recursive type alias cycle: {cycle}",
                    )
                return self._resolve_alias(
                    declaration,
                    node,
                    (*resolving, type_.name),
                )
        return IrType(
            type_.kind,
            type_.name,
            tuple(
                self._resolve_alias(argument, node, resolving)
                for argument in type_.arguments
            ),
            size=type_.size,
        )

    def _coerce(self, value: IrValue, target: IrType, node: object) -> IrValue:
        if value.type == target:
            return value
        if _same_ir_type(
            self._resolve_alias(value.type, node),
            self._resolve_alias(target, node),
        ):
            cast_value = self._emit("cast", [value], target)
            assert cast_value is not None
            return cast_value
        if target.kind == "union":
            matching_alternative = next(
                (
                    index
                    for index, alternative in enumerate(target.arguments)
                    if alternative == value.type
                ),
                None,
            )
            if matching_alternative is not None:
                wrapped = self._emit(
                    "make_union",
                    [str(matching_alternative), value],
                    target,
                )
                assert wrapped is not None
                return wrapped
            if value.type.kind == "named" and value.type.name == "null":
                zero_value = self._emit("zero_init", [], target)
                assert zero_value is not None
                return zero_value
            integer_alternative = next(
                (
                    index
                    for index, alternative in enumerate(target.arguments)
                    if value.type.kind == "named"
                    and alternative.kind == "named"
                    and value.type.name in _INTEGER_TYPES
                    and alternative.name in _INTEGER_TYPES
                ),
                None,
            )
            if integer_alternative is not None:
                converted = self._coerce(
                    value,
                    target.arguments[integer_alternative],
                    node,
                )
                wrapped = self._emit(
                    "make_union",
                    [str(integer_alternative), converted],
                    target,
                )
                assert wrapped is not None
                return wrapped
        if value.type.kind == "named" and value.type.name == "null":
            if target.kind in ("ptr", "func") or (
                target.kind == "named"
                and (
                    target.name == "std::string"
                    or bool(target.arguments)
                )
            ):
                cast_value = self._emit("cast", [value], target)
                assert cast_value is not None
                return cast_value
            if target.kind == "void":
                raise _lowering_error(
                    self.source_path,
                    node,
                    "null cannot initialize a void value",
                )
            zero_value = self._emit("zero_init", [], target)
            assert zero_value is not None
            return zero_value
        if (
            value.type.kind == "named"
            and target.kind == "named"
            and value.type.name in _INTEGER_TYPES
            and target.name in _INTEGER_TYPES
        ):
            cast_value = self._emit("cast", [value], target)
            assert cast_value is not None
            return cast_value
        raise _lowering_error(
            self.source_path,
            node,
            f"cannot lower implicit conversion from '{value.type}' to '{target}'",
        )

    def _coerce_method_receiver(
        self,
        value: IrValue,
        target: IrType,
        node: object,
    ) -> IrValue:
        actual_type = self._resolve_alias(value.type, node)
        expected_type = self._resolve_alias(target, node)
        if (
            actual_type.kind == "named"
            and expected_type.kind == "named"
            and actual_type.arguments
            and len(actual_type.arguments) == len(expected_type.arguments)
            and all(
                _same_ir_type(actual, expected)
                for actual, expected in zip(
                    actual_type.arguments,
                    expected_type.arguments,
                )
            )
        ):
            if value.type == target:
                return value
            cast_value = self._emit("cast", [value], target)
            assert cast_value is not None
            return cast_value
        return self._coerce(value, target, node)

    def _lower_block(self, block: ast.BlockStatement, create_scope: bool) -> bool:
        if create_scope:
            self.scopes.append({})
        try:
            for statement in block.statements:
                if self._lower_statement(statement):
                    return True
            return False
        finally:
            if create_scope:
                self.scopes.pop()

    def _lower_statement(self, statement: ast.Statement) -> bool:
        if isinstance(statement, ast.VariableDeclarationStatement):
            if statement.name in self.scopes[-1]:
                raise _lowering_error(
                    self.source_path,
                    statement,
                    f"duplicate local '{statement.name}'",
                )
            mutable = statement.keyword == "mut"
            if statement.initializer is None:
                if not mutable or statement.var_type is None:
                    raise _lowering_error(
                        self.source_path,
                        statement,
                        f"uninitialized local '{statement.name}' requires a mutable declaration with an explicit type",
                    )
                declared_type = _ast_type_to_ir(
                    statement.var_type,
                    self.type_substitutions,
                )
                slot_value = self._emit(
                    "alloca",
                    result_type=IrType("ptr", arguments=(declared_type,)),
                )
                assert slot_value is not None
                self.scopes[-1][statement.name] = _LocalBinding(
                    declared_type,
                    slot_value,
                    mutable=True,
                    slot=True,
                )
                return False

            value = self._lower_expression(statement.initializer)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    statement.initializer,
                    "void expression cannot initialize a local variable",
                )
            declared_type = (
                _ast_type_to_ir(statement.var_type, self.type_substitutions)
                if statement.var_type is not None
                else value.type
            )
            value = self._coerce(value, declared_type, statement)
            binding_value = value
            slot = False
            if mutable or declared_type.kind == "array":
                slot_value = self._emit(
                    "alloca",
                    result_type=IrType("ptr", arguments=(declared_type,)),
                )
                assert slot_value is not None
                self._emit("store", [value, slot_value])
                binding_value = slot_value
                slot = True
            self.scopes[-1][statement.name] = _LocalBinding(
                declared_type,
                binding_value,
                mutable=mutable,
                slot=slot,
            )
            return False

        if isinstance(statement, ast.ExpressionStatement):
            self._lower_expression(statement.expression)
            return False

        if isinstance(statement, ast.ReturnStatement):
            if self.signature.return_type == VOID:
                if statement.value is not None:
                    raise _lowering_error(
                        self.source_path,
                        statement,
                        "void function cannot return a value",
                    )
                self.block.instructions.append(IrInstruction("ret"))
            else:
                if statement.value is None:
                    raise _lowering_error(
                        self.source_path,
                        statement,
                        f"return value required; expected '{self.signature.return_type}'",
                    )
                value = self._lower_expression(statement.value)
                if value is None:
                    raise _lowering_error(
                        self.source_path,
                        statement.value,
                        "void expression cannot be returned as a value",
                    )
                value = self._coerce(value, self.signature.return_type, statement)
                self.block.instructions.append(IrInstruction("ret", [value]))
            return True

        if isinstance(statement, ast.BlockStatement):
            return self._lower_block(statement, create_scope=True)

        if isinstance(statement, ast.IfStatement):
            return self._lower_if(statement)
        if isinstance(statement, ast.WhileStatement):
            return self._lower_while(statement)
        if isinstance(statement, ast.ForStatement):
            return self._lower_for(statement)
        if isinstance(statement, ast.LoopStatement):
            return self._lower_loop(statement)
        if isinstance(statement, ast.DoWhileStatement):
            return self._lower_do_while(statement)
        if isinstance(statement, ast.BreakStatement):
            context = self._find_loop(statement.label, statement)
            context.has_break = True
            self._branch(context.break_block)
            return True
        if isinstance(statement, ast.ContinueStatement):
            context = self._find_loop(statement.label, statement)
            context.has_continue = True
            self._branch(context.continue_block)
            return True
        raise _lowering_error(
            self.source_path,
            statement,
            f"{type(statement).__name__} is not supported by IR lowering",
        )

    def _lower_scoped_statement(self, statement: ast.Statement) -> bool:
        self.scopes.append({})
        try:
            if isinstance(statement, ast.BlockStatement):
                return self._lower_block(statement, create_scope=False)
            return self._lower_statement(statement)
        finally:
            self.scopes.pop()

    def _lower_condition(self, expression: ast.Expression) -> IrValue:
        value = self._lower_expression(expression)
        if value is None:
            raise _lowering_error(
                self.source_path,
                expression,
                "condition expression cannot be void",
            )
        if value.type != BOOL:
            raise _lowering_error(
                self.source_path,
                expression,
                f"condition must be bool, got '{value.type}'",
            )
        return value

    def _lower_if(self, statement: ast.IfStatement) -> bool:
        condition = self._lower_condition(statement.condition)
        then_block = self._new_block("if.then")

        if statement.else_branch is None:
            merge_block = self._new_block("if.end")
            self._conditional_branch(condition, then_block, merge_block, statement.condition)
            self.block = then_block
            then_terminated = self._lower_scoped_statement(statement.then_branch)
            if not then_terminated:
                self._branch(merge_block)
            self.block = merge_block
            return False

        else_block = self._new_block("if.else")
        merge_block = self._new_block("if.end")
        self._conditional_branch(condition, then_block, else_block, statement.condition)

        self.block = then_block
        then_terminated = self._lower_scoped_statement(statement.then_branch)
        if not then_terminated:
            self._branch(merge_block)

        self.block = else_block
        else_terminated = self._lower_scoped_statement(statement.else_branch)
        if not else_terminated:
            self._branch(merge_block)

        if then_terminated and else_terminated:
            self.function.blocks.remove(merge_block)
            return True
        self.block = merge_block
        return False

    def _find_loop(self, label: str | None, node: object) -> _LoopContext:
        for context in reversed(self.loop_stack):
            if label is None or context.label == label:
                return context
        if label is None:
            message = "break or continue used outside a loop"
        else:
            message = f"unknown loop label '{label}'"
        raise _lowering_error(self.source_path, node, message)

    def _lower_while(self, statement: ast.WhileStatement) -> bool:
        condition_block = self._new_block("while.cond")
        body_block = self._new_block("while.body")
        exit_block = self._new_block("while.end")
        self._branch(condition_block)

        self.block = condition_block
        condition = self._lower_condition(statement.condition)
        self._conditional_branch(condition, body_block, exit_block, statement.condition)

        context = _LoopContext(statement.label, exit_block, condition_block)
        self.loop_stack.append(context)
        try:
            self.block = body_block
            body_terminated = self._lower_scoped_statement(statement.body)
            if not body_terminated:
                self._branch(condition_block)
        finally:
            self.loop_stack.pop()

        self.block = exit_block
        return False

    def _lower_for(self, statement: ast.ForStatement) -> bool:
        self.scopes.append({})
        try:
            if statement.init is not None and self._lower_statement(statement.init):
                return True

            condition_block = self._new_block("for.cond")
            body_block = self._new_block("for.body")
            step_block = self._new_block("for.step")
            exit_block = self._new_block("for.end")
            self._branch(condition_block)

            self.block = condition_block
            if statement.condition is None:
                self._branch(body_block)
            else:
                condition = self._lower_condition(statement.condition)
                self._conditional_branch(condition, body_block, exit_block, statement.condition)

            context = _LoopContext(statement.label, exit_block, step_block)
            self.loop_stack.append(context)
            try:
                self.block = body_block
                body_terminated = self._lower_scoped_statement(statement.body)
                if not body_terminated:
                    self._branch(step_block)

                self.block = step_block
                if statement.step is not None:
                    self._lower_expression(statement.step)
                if not self._is_terminated(self.block):
                    self._branch(condition_block)
            finally:
                self.loop_stack.pop()

            if statement.condition is None and not context.has_break:
                self.function.blocks.remove(exit_block)
                return True
            self.block = exit_block
            return False
        finally:
            self.scopes.pop()

    def _lower_loop(self, statement: ast.LoopStatement) -> bool:
        body_block = self._new_block("loop.body")
        exit_block = self._new_block("loop.end")
        self._branch(body_block)

        context = _LoopContext(statement.label, exit_block, body_block)
        self.loop_stack.append(context)
        try:
            self.block = body_block
            body_terminated = self._lower_scoped_statement(statement.body)
            if not body_terminated:
                self._branch(body_block)
        finally:
            self.loop_stack.pop()

        if not context.has_break:
            self.function.blocks.remove(exit_block)
            return True
        self.block = exit_block
        return False

    def _lower_do_while(self, statement: ast.DoWhileStatement) -> bool:
        body_block = self._new_block("do.body")
        condition_block = self._new_block("do.cond")
        exit_block = self._new_block("do.end")
        self._branch(body_block)

        context = _LoopContext(statement.label, exit_block, condition_block)
        self.loop_stack.append(context)
        try:
            self.block = body_block
            body_terminated = self._lower_scoped_statement(statement.body)
            if not body_terminated:
                self._branch(condition_block)

            if body_terminated and not context.has_break and not context.has_continue:
                self.function.blocks.remove(condition_block)
                self.function.blocks.remove(exit_block)
                return True

            self.block = condition_block
            condition = self._lower_condition(statement.condition)
            self._conditional_branch(condition, body_block, exit_block, statement.condition)
        finally:
            self.loop_stack.pop()

        self.block = exit_block
        return False

    def _lower_expression(self, expression: ast.Expression) -> IrValue | None:
        if isinstance(expression, ast.LiteralExpression):
            return self._lower_literal(expression)

        if isinstance(expression, ast.NameExpression):
            if len(expression.path.parts) != 1:
                enum_variant = self._find_enum_variant(expression.path.parts)
                if enum_variant is not None:
                    enum_type, variant = enum_variant
                    return self._lower_enum_variant(
                        enum_type,
                        variant,
                        [],
                        expression,
                    )
                signature = self.signatures.get(str(expression.path))
                if signature is not None:
                    return self._lower_function_reference(signature, expression)
                raise _lowering_error(
                    self.source_path,
                    expression,
                    f"qualified value '{expression.path}' is not a local variable",
                )
            binding = self._binding(expression.path.parts[0])
            if binding is not None:
                return self._read_binding(binding[1])
            signature = self.signatures.get(expression.path.parts[0])
            if signature is not None:
                return self._lower_function_reference(signature, expression)
            raise _lowering_error(
                self.source_path,
                expression,
                f"unknown local '{expression.path.parts[0]}'",
            )

        if isinstance(expression, ast.LambdaExpression):
            return self._lower_lambda(expression)

        if isinstance(expression, ast.BinaryExpression):
            if expression.operator in (
                ast.BinaryOperator.LOGIC_AND,
                ast.BinaryOperator.LOGIC_OR,
            ):
                return self._lower_logical_expression(expression)
            left = self._lower_expression(expression.left)
            right = self._lower_expression(expression.right)
            if left is None or right is None:
                raise _lowering_error(
                    self.source_path,
                    expression,
                    "binary operands cannot be void",
                )
            return self._lower_binary_values(left, right, expression.operator, expression)

        if isinstance(expression, ast.UnaryExpression):
            operand = self._lower_expression(expression.operand)
            if operand is None:
                raise _lowering_error(
                    self.source_path,
                    expression,
                    "unary operand cannot be void",
                )
            if expression.operator is ast.UnaryOperator.LOGIC_NOT:
                if operand.type != BOOL:
                    raise _lowering_error(
                        self.source_path,
                        expression,
                        f"logical negation requires bool, got '{operand.type}'",
                    )
                result_type = BOOL
            elif expression.operator is ast.UnaryOperator.POINTER_ADDRESS:
                result_type = IrType("ptr", arguments=(operand.type,))
            elif expression.operator is ast.UnaryOperator.POINTER_DEREFERENCE:
                if operand.type.kind != "ptr" or not operand.type.arguments:
                    raise _lowering_error(
                        self.source_path,
                        expression,
                        "cannot lower dereference of a non-pointer value",
                    )
                result_type = operand.type.arguments[0]
            else:
                result_type = operand.type
            result = self._emit("unary", [operand], result_type, str(expression.operator))
            assert result is not None
            return result

        if isinstance(expression, ast.AssignmentExpression):
            return self._lower_assignment(expression)

        if isinstance(expression, ast.CallExpression):
            return self._lower_call(expression)

        if isinstance(expression, ast.MacroInvocationExpression):
            if expression.expansion is None:
                raise _lowering_error(
                    self.source_path,
                    expression,
                    f"unknown macro '${expression.name}'",
                )
            return self._lower_expression(expression.expansion)

        if isinstance(expression, ast.TernaryExpression):
            return self._lower_ternary(expression)

        if isinstance(expression, ast.MemberExpression):
            return self._lower_member(expression)
        elif isinstance(expression, ast.IndexExpression):
            return self._lower_index(expression)
        else:
            message = f"{type(expression).__name__} is not supported by IR lowering"
        raise _lowering_error(self.source_path, expression, message)

    def _lower_literal(self, expression: ast.LiteralExpression) -> IrValue:
        token = expression.token
        value = token.value or ""
        if token.kind is TokenKind.INTEGER:
            suffix = _integer_suffix(value)
            type_ = IrType("named", suffix or "i32")
            literal = re.sub(r"(?i)(?:usize|isize|[iu]\d+)$", "", value)
        elif token.kind is TokenKind.FLOAT:
            suffix_match = re.search(r"(?i)f(\d+)$", value)
            type_ = IrType("named", f"f{suffix_match.group(1)}" if suffix_match else "f64")
            literal = re.sub(r"(?i)f\d+$", "", value)
        elif token.kind is TokenKind.BOOLEAN:
            type_ = BOOL
            literal = value.lower()
        elif token.kind is TokenKind.STRING:
            type_ = IrType("named", "std::string")
            literal = repr(value)
        elif token.kind is TokenKind.CHAR:
            type_ = IrType("named", "char")
            literal = repr(value)
        elif token.kind is TokenKind.BYTE:
            type_ = IrType("named", "u8")
            literal = str(ord(value))
        elif token.kind is TokenKind.NULL:
            type_ = IrType("named", "null")
            literal = "null"
        else:
            raise _lowering_error(
                self.source_path,
                expression,
                f"literal kind '{token.kind.name}' is not supported by IR lowering",
            )
        result = self._emit("const", [literal], type_)
        assert result is not None
        return result

    def _lower_binary_values(
        self,
        left: IrValue,
        right: IrValue,
        operator: ast.BinaryOperator,
        node: object,
    ) -> IrValue:
        right = self._coerce(right, left.type, node)
        result_type = BOOL if operator in _COMPARISON_OPERATORS else left.type
        result = self._emit("binop", [left, right], result_type, str(operator))
        assert result is not None
        return result

    def _lower_logical_expression(self, expression: ast.BinaryExpression) -> IrValue:
        left = self._lower_condition(expression.left)
        right_block = self._new_block("logic.rhs")
        short_block = self._new_block("logic.short")
        merge_block = self._new_block("logic.end")

        if expression.operator is ast.BinaryOperator.LOGIC_AND:
            self._conditional_branch(left, right_block, short_block, expression)
            short_value = "false"
        else:
            self._conditional_branch(left, short_block, right_block, expression)
            short_value = "true"

        self.block = short_block
        short_result = self._emit("const", [short_value], BOOL)
        assert short_result is not None
        short_predecessor = self.block.name
        self._branch(merge_block)

        self.block = right_block
        right_result = self._lower_condition(expression.right)
        right_predecessor = self.block.name
        self._branch(merge_block)

        self.block = merge_block
        result = self._emit(
            "phi",
            [
                IrPhiIncoming(short_result, short_predecessor),
                IrPhiIncoming(right_result, right_predecessor),
            ],
            BOOL,
        )
        assert result is not None
        return result

    def _lower_ternary(self, expression: ast.TernaryExpression) -> IrValue:
        condition = self._lower_condition(expression.condition)
        true_block = self._new_block("ternary.true")
        false_block = self._new_block("ternary.false")
        merge_block = self._new_block("ternary.end")
        self._conditional_branch(condition, true_block, false_block, expression.condition)

        self.block = true_block
        true_value = self._lower_expression(expression.true_expr)
        if true_value is None:
            raise _lowering_error(
                self.source_path,
                expression.true_expr,
                "ternary branches cannot be void",
            )
        true_predecessor = self.block.name
        self._branch(merge_block)

        self.block = false_block
        false_value = self._lower_expression(expression.false_expr)
        if false_value is None:
            raise _lowering_error(
                self.source_path,
                expression.false_expr,
                "ternary branches cannot be void",
            )
        false_value = self._coerce(false_value, true_value.type, expression.false_expr)
        false_predecessor = self.block.name
        self._branch(merge_block)

        self.block = merge_block
        result = self._emit(
            "phi",
            [
                IrPhiIncoming(true_value, true_predecessor),
                IrPhiIncoming(false_value, false_predecessor),
            ],
            true_value.type,
        )
        assert result is not None
        return result

    def _lower_assignment(self, expression: ast.AssignmentExpression) -> IrValue:
        if isinstance(expression.target, ast.IndexExpression):
            return self._lower_index_assignment(expression)
        if not isinstance(expression.target, ast.NameExpression) or len(expression.target.path.parts) != 1:
            raise _lowering_error(
                self.source_path,
                expression.target,
                "only assignments to local variables are supported by IR lowering",
            )
        name = expression.target.path.parts[0]
        binding = self._binding(name)
        if binding is None:
            raise _lowering_error(self.source_path, expression.target, f"unknown local '{name}'")
        _, local_binding = binding
        if not local_binding.mutable:
            raise _lowering_error(
                self.source_path,
                expression.target,
                f"cannot assign to immutable local '{name}'",
            )
        if expression.operator is ast.AssignmentOperator.ASSIGN:
            value = self._lower_expression(expression.value)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    expression.value,
                    "void expression cannot be assigned to a local",
                )
            result = self._coerce(value, local_binding.type, expression)
        else:
            current_value = self._read_binding(local_binding)
            value = self._lower_expression(expression.value)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    expression.value,
                    "void expression cannot be assigned to a local",
                )
            operator = _ASSIGNMENT_BINARY_OPERATORS[expression.operator]
            result = self._lower_binary_values(current_value, value, operator, expression)
            result = self._coerce(result, current_value.type, expression)
        self._store_binding(local_binding, result)
        return result

    def _lower_index_assignment(
        self,
        expression: ast.AssignmentExpression,
    ) -> IrValue:
        assert isinstance(expression.target, ast.IndexExpression)
        target = expression.target
        collection: IrValue | None = None
        if (
            isinstance(target.object, ast.NameExpression)
            and len(target.object.path.parts) == 1
        ):
            binding = self._binding(target.object.path.parts[0])
            if binding is not None and binding[1].type.kind == "array":
                if not binding[1].slot:
                    raise _lowering_error(
                        self.source_path,
                        target.object,
                        "fixed array storage is unavailable for indexed assignment",
                    )
                collection = binding[1].value
        if collection is None:
            collection = self._lower_expression(target.object)
        if collection is None:
            raise _lowering_error(
                self.source_path,
                target.object,
                "void expression cannot be indexed",
            )
        if collection.type.kind == "array":
            raise _lowering_error(
                self.source_path,
                target.object,
                "indexed assignment to a temporary fixed array is not supported",
            )

        index = self._lower_expression(target.index)
        if index is None:
            raise _lowering_error(
                self.source_path,
                target.index,
                "void expression cannot be used as an index",
            )
        pointer, element_type = self._lower_index_pointer(
            collection,
            index,
            target,
        )
        current_value = None
        if expression.operator is not ast.AssignmentOperator.ASSIGN:
            current_value = self._emit("load", [pointer], element_type)
            assert current_value is not None
        value = self._lower_expression(expression.value)
        if value is None:
            raise _lowering_error(
                self.source_path,
                expression.value,
                "void expression cannot be assigned to an index",
            )
        if expression.operator is ast.AssignmentOperator.ASSIGN:
            result = self._coerce(value, element_type, expression)
        else:
            operator = _ASSIGNMENT_BINARY_OPERATORS[expression.operator]
            result = self._lower_binary_values(
                current_value,
                value,
                operator,
                expression,
            )
            result = self._coerce(result, element_type, expression)
        self._emit("store", [result, pointer])
        return result

    def _lower_function_reference(
        self,
        signature: _FunctionSignature,
        node: object,
    ) -> IrValue:
        if signature.type_parameters:
            raise _lowering_error(
                self.source_path,
                node,
                f"generic function '{signature.declaration.name}' cannot be used "
                "as a value without concrete type arguments",
            )
        function_type = IrType(
            "func",
            arguments=signature.parameter_types + (signature.return_type,),
        )
        result = self._emit(
            "function_ref",
            [signature.ir_name],
            function_type,
        )
        assert result is not None
        return result

    def _lower_lambda(self, expression: ast.LambdaExpression) -> IrValue:
        if expression.parameters.default:
            raise _lowering_error(
                self.source_path,
                expression,
                "lambda default arguments are not supported by IR lowering",
            )
        if self.generic_specializer is None:
            raise _lowering_error(
                self.source_path,
                expression,
                "lambda lowering requires a module function registry",
            )

        lambda_name = f"{self.signature.ir_name}$lambda.{self.next_lambda}"
        self.next_lambda += 1
        while lambda_name in self.generic_specializer.module.functions:
            lambda_name = f"{self.signature.ir_name}$lambda.{self.next_lambda}"
            self.next_lambda += 1

        parameters = tuple(expression.parameters.positional)
        parameter_types = tuple(
            _ast_type_to_ir(parameter.type, self.type_substitutions)
            for parameter in parameters
        )
        return_type = _ast_type_to_ir(
            expression.return_type,
            self.type_substitutions,
        )
        declaration = ast.DeclareFunctionStatement(
            lambda_name,
            expression.parameters,
            expression.return_type,
            expression.body,
        )
        signature = _FunctionSignature(
            declaration=declaration,
            ir_name=lambda_name,
            parameters=parameters,
            parameter_types=parameter_types,
            return_type=return_type,
            minimum_arguments=len(parameters),
            module_id=self.signature.module_id,
            source_path=self.source_path,
            type_substitutions=tuple(self.type_substitutions.items()),
        )
        function = IrFunction(
            lambda_name,
            [
                IrValue(type_, f"%{parameter.name}")
                for parameter, type_ in zip(parameters, parameter_types)
            ],
            return_type,
            [IrBlock("entry")],
        )
        self.generic_specializer.module.add_function(function)
        body_lowerer = _FunctionLowerer(
            self.source_path,
            signature,
            self.signatures,
            function,
            generic_specializer=self.generic_specializer,
            composite_types=self.composite_types,
            enum_types=self.enum_types,
        )
        body_lowerer.lower_function_body(expression.body)

        function_type = IrType("func", arguments=parameter_types + (return_type,))
        result = self._emit(
            "function_ref",
            [lambda_name],
            function_type,
        )
        assert result is not None
        return result

    def _lower_indirect_call(
        self,
        expression: ast.CallExpression,
        callee: IrValue,
    ) -> IrValue | None:
        if callee.type.kind != "func" or not callee.type.arguments:
            raise _lowering_error(
                self.source_path,
                expression,
                f"value of type '{callee.type}' is not callable",
            )
        parameter_types = callee.type.arguments[:-1]
        return_type = callee.type.arguments[-1]
        if len(expression.arguments) != len(parameter_types):
            raise _lowering_error(
                self.source_path,
                expression,
                f"function value expects {len(parameter_types)} arguments, "
                f"got {len(expression.arguments)}",
            )

        arguments = []
        for argument, parameter_type in zip(
            expression.arguments,
            parameter_types,
        ):
            value = self._lower_expression(argument)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    argument,
                    "void expression cannot be used as a call argument",
                )
            arguments.append(self._coerce(value, parameter_type, argument))

        if return_type == VOID:
            self.block.instructions.append(
                IrInstruction("call_indirect", [callee, *arguments])
            )
            return None
        result = self._emit(
            "call_indirect",
            [callee, *arguments],
            return_type,
        )
        return result

    def _lower_call(self, expression: ast.CallExpression) -> IrValue | None:
        method_receiver: IrValue | None = None
        method_signature: _FunctionSignature | None = None
        if isinstance(expression.callee, ast.MemberExpression):
            method_receiver = self._lower_expression(expression.callee.object)
            if method_receiver is None:
                raise _lowering_error(
                    self.source_path,
                    expression.callee.object,
                    "void expression cannot be a method receiver",
                )
            if method_receiver.type.kind != "named":
                raise _lowering_error(
                    self.source_path,
                    expression.callee,
                    f"method calls are not supported for type '{method_receiver.type}'",
                )
            method_name = expression.callee.member
            type_name = method_receiver.type.name
            resolved_method = expression.callee.resolved_method
            if resolved_method is not None:
                if self.generic_specializer is not None:
                    method_signature = self.generic_specializer.method_signatures.get(
                        id(resolved_method)
                    )
                if method_signature is None:
                    raise _lowering_error(
                        self.source_path,
                        expression.callee,
                        f"method '{method_name}' has no IR signature",
                    )
            else:
                method_signature = self.signatures.get(
                    f"{type_name}::{method_name}"
                )
                if method_signature is None:
                    receiver_type = self._resolve_alias(
                        method_receiver.type,
                        expression.callee.object,
                    )
                    if receiver_type.kind == "named":
                        method_signature = self.signatures.get(
                            f"{receiver_type.name}::{method_name}"
                        )
            if method_signature is None:
                return self._lower_indirect_call(
                    expression,
                    self._lower_member_value(
                        expression.callee,
                        method_receiver,
                    ),
                )
            name = method_signature.ir_name
        else:
            if isinstance(expression.callee, ast.NamePath):
                path_parts = expression.callee.parts
                if len(path_parts) == 1:
                    binding = self._binding(path_parts[0])
                    if binding is not None:
                        return self._lower_indirect_call(
                            expression,
                            self._read_binding(binding[1]),
                        )
            elif isinstance(expression.callee, ast.NameExpression):
                path_parts = expression.callee.path.parts
                if len(path_parts) == 1:
                    binding = self._binding(path_parts[0])
                    if binding is not None:
                        return self._lower_indirect_call(
                            expression,
                            self._read_binding(binding[1]),
                        )
            elif isinstance(expression.callee, ast.LambdaExpression):
                callee = self._lower_lambda(expression.callee)
                return self._lower_indirect_call(expression, callee)

            if isinstance(expression.callee, ast.NamePath):
                name = str(expression.callee)
            elif isinstance(expression.callee, ast.NameExpression):
                name = str(expression.callee.path)
            else:
                raise _lowering_error(
                    self.source_path,
                    expression,
                    "only direct function calls are supported by IR lowering",
                )

        signature = method_signature or self.signatures.get(name)
        enum_variant = self._find_enum_variant(tuple(name.split("::")))
        if signature is None and enum_variant is not None:
            enum_type, variant = enum_variant
            return self._lower_enum_variant(
                enum_type,
                variant,
                expression.arguments,
                expression,
            )
        composite_type = self.composite_types.get(name)
        if signature is None and composite_type is not None:
            return self._lower_composite_constructor(
                name,
                composite_type,
                expression,
            )
        if signature is None and name != "debug::print":
            raise _lowering_error(
                self.source_path,
                expression,
                f"unknown function '{name}' in this module",
            )

        if signature is None:
            arguments: list[IrValue] = []
            for argument in expression.arguments:
                value = self._lower_expression(argument)
                if value is None:
                    raise _lowering_error(
                        self.source_path,
                        argument,
                        "void expression cannot be used as a call argument",
                    )
                arguments.append(value)
            if name == "debug::print":
                self.block.instructions.append(
                    IrInstruction("debug_print", arguments)
                )
                return None
            self.block.instructions.append(IrInstruction("call", [name, *arguments]))
            return None

        receiver_count = int(
            method_signature is not None and method_signature.has_receiver
        )
        minimum = signature.minimum_arguments
        maximum = len(signature.parameters) - receiver_count
        count = len(expression.arguments)
        if count < minimum or count > maximum:
            raise _lowering_error(
                self.source_path,
                expression,
                f"function '{name}' expects {minimum}..{maximum} arguments, got {count}",
            )

        lowered_arguments: list[IrValue] = []
        argument_nodes: list[object] = []
        if receiver_count:
            assert method_receiver is not None
            lowered_arguments.append(method_receiver)
            argument_nodes.append(expression.callee.object)
        for argument in expression.arguments:
            value = self._lower_expression(argument)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    argument,
                    "void expression cannot be used as a call argument",
                )
            lowered_arguments.append(value)
            argument_nodes.append(argument)

        if signature.type_parameters:
            if self.generic_specializer is None:
                raise _lowering_error(
                    self.source_path,
                    expression,
                    f"generic function '{name}' is not supported by IR lowering",
                )
            fixed_substitutions: dict[str, IrType] = {}
            if method_signature is not None and signature.owner_type_parameters:
                assert method_receiver is not None
                receiver_type = self._resolve_alias(
                    method_receiver.type,
                    expression.callee.object,
                )
                if len(receiver_type.arguments) != len(
                    signature.owner_type_parameters
                ):
                    raise _lowering_error(
                        self.source_path,
                        expression.callee,
                        f"cannot infer class type arguments from "
                        f"'{method_receiver.type}'",
                    )
                fixed_substitutions.update(
                    zip(
                        signature.owner_type_parameters,
                        receiver_type.arguments,
                    )
                )
            signature = self.generic_specializer.instantiate(
                signature,
                lowered_arguments,
                expression,
                fixed_substitutions,
            )

        arguments = []
        for index, (value, argument) in enumerate(
            zip(lowered_arguments, argument_nodes)
        ):
            target = signature.parameter_types[index]
            if receiver_count and index == 0:
                arguments.append(
                    self._coerce_method_receiver(value, target, argument)
                )
            else:
                arguments.append(self._coerce(value, target, argument))

        provided_count = len(arguments)
        if provided_count < len(signature.parameters):
            default_scope = {
                parameter.name: _LocalBinding(value.type, value)
                for parameter, value in zip(
                    signature.parameters[:provided_count],
                    arguments,
                )
            }
            saved_scopes = self.scopes
            self.scopes = [default_scope]
            try:
                for index in range(provided_count, len(signature.parameters)):
                    parameter = signature.parameters[index]
                    if not isinstance(parameter, ast.DefaultArgument):
                        raise _lowering_error(
                            self.source_path,
                            expression,
                            f"missing required argument '{parameter.name}'",
                        )
                    value = self._lower_expression(parameter.default_value)
                    if value is None:
                        raise _lowering_error(
                            self.source_path,
                            parameter.default_value,
                            "void expression cannot be used as a default argument",
                        )
                    value = self._coerce(value, signature.parameter_types[index], parameter.default_value)
                    arguments.append(value)
                    default_scope[parameter.name] = _LocalBinding(value.type, value)
            finally:
                self.scopes = saved_scopes

        if signature.return_type == VOID:
            self.block.instructions.append(
                IrInstruction("call", [signature.ir_name, *arguments])
            )
            return None
        result = self._emit(
            "call",
            [signature.ir_name, *arguments],
            signature.return_type,
        )
        if (
            result is not None
            and receiver_count
            and method_receiver is not None
            and signature.return_type == signature.parameter_types[0]
        ):
            return self._coerce_method_receiver(
                result,
                method_receiver.type,
                expression,
            )
        return result

    def _lower_composite_constructor(
        self,
        name: str,
        composite_type: _CompositeTypeInfo,
        expression: ast.CallExpression,
    ) -> IrValue:
        if composite_type.type_parameters:
            raise _lowering_error(
                self.source_path,
                expression,
                f"generic composite constructor '{name}' is not supported by IR lowering",
            )
        if len(expression.arguments) != len(composite_type.fields):
            raise _lowering_error(
                self.source_path,
                expression,
                f"composite '{name}' expects {len(composite_type.fields)} fields, "
                f"got {len(expression.arguments)}",
            )

        values = []
        for argument, (_, field_type) in zip(
            expression.arguments,
            composite_type.fields,
        ):
            value = self._lower_expression(argument)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    argument,
                    "void expression cannot initialize a composite field",
                )
            values.append(self._coerce(value, field_type, argument))

        result = self._emit(
            "make_struct",
            values,
            _substitute_ir_type(
                IrType("named", name),
                self.type_substitutions,
            ),
        )
        assert result is not None
        return result

    def _lower_member(self, expression: ast.MemberExpression) -> IrValue:
        value = self._lower_expression(expression.object)
        if value is None:
            raise _lowering_error(
                self.source_path,
                expression.object,
                "void expression has no members",
            )
        return self._lower_member_value(expression, value)

    def _lower_member_value(
        self,
        expression: ast.MemberExpression,
        value: IrValue,
    ) -> IrValue:
        if value.type.kind != "named":
            raise _lowering_error(
                self.source_path,
                expression,
                f"member access is not supported for type '{value.type}'",
            )

        composite_type = self.composite_types.get(value.type.name)
        if composite_type is None:
            raise _lowering_error(
                self.source_path,
                expression,
                f"type '{value.type.name}' has no lowerable member layout",
            )
        field_index = next(
            (
                index
                for index, (field_name, _) in enumerate(composite_type.fields)
                if field_name == expression.member
            ),
            None,
        )
        if field_index is None:
            raise _lowering_error(
                self.source_path,
                expression,
                f"type '{value.type.name}' has no field '{expression.member}'",
            )

        substitutions = dict(self.type_substitutions)
        substitutions.update(
            zip(composite_type.type_parameters, value.type.arguments)
        )
        field_type = _substitute_ir_type(
            composite_type.fields[field_index][1],
            substitutions,
        )
        result = self._emit(
            "extract_value",
            [value, str(field_index)],
            field_type,
        )
        assert result is not None
        return result

    def _lower_index(self, expression: ast.IndexExpression) -> IrValue:
        collection = None
        if (
            isinstance(expression.object, ast.NameExpression)
            and len(expression.object.path.parts) == 1
        ):
            binding = self._binding(expression.object.path.parts[0])
            if binding is not None and binding[1].type.kind == "array":
                collection = binding[1].value
        if collection is None:
            collection = self._lower_expression(expression.object)
        if collection is None:
            raise _lowering_error(
                self.source_path,
                expression.object,
                "void expression cannot be indexed",
            )
        index = self._lower_expression(expression.index)
        if index is None:
            raise _lowering_error(
                self.source_path,
                expression.index,
                "void expression cannot be used as an index",
            )
        if index.type.kind != "named" or index.type.name not in _INTEGER_TYPES:
            raise _lowering_error(
                self.source_path,
                expression.index,
                f"array index must be an integer, got '{index.type}'",
            )

        if collection.type.kind == "struct" and collection.type.name.startswith("("):
            constant_index = _integer_constant(expression.index)
            if constant_index is None:
                raise _lowering_error(
                    self.source_path,
                    expression.index,
                    "tuple index must be a compile-time integer",
                )
            if constant_index < 0 or constant_index >= len(collection.type.arguments):
                raise _lowering_error(
                    self.source_path,
                    expression.index,
                    f"tuple index {constant_index} is out of range",
                )
            result = self._emit(
                "extract_value",
                [collection, str(constant_index)],
                collection.type.arguments[constant_index],
            )
            assert result is not None
            return result

        pointer, element_type = self._lower_index_pointer(
            collection,
            index,
            expression,
        )
        result = self._emit("load", [pointer], element_type)
        assert result is not None
        return result

    def _lower_index_pointer(
        self,
        collection: IrValue,
        index: IrValue,
        expression: ast.IndexExpression,
    ) -> tuple[IrValue, IrType]:
        if index.type.kind != "named" or index.type.name not in _INTEGER_TYPES:
            raise _lowering_error(
                self.source_path,
                expression.index,
                f"array index must be an integer, got '{index.type}'",
            )

        collection_type = collection.type
        resolved_type = self._resolve_alias(collection_type, expression.object)
        if (
            resolved_type.kind == "named"
            and resolved_type.name == "std::string"
            and resolved_type != collection_type
        ):
            collection = self._coerce(
                collection,
                resolved_type,
                expression.object,
            )
            collection_type = resolved_type
        if collection_type.kind == "array" and collection_type.arguments:
            element_type = collection_type.arguments[0]
            array_size = collection_type.size
        elif collection_type.kind == "ptr" and collection_type.arguments:
            pointee = collection_type.arguments[0]
            if pointee.kind == "array" and pointee.arguments:
                element_type = pointee.arguments[0]
                array_size = pointee.size
            else:
                element_type = pointee
                array_size = None
        elif collection_type.kind == "named" and collection_type.name == "std::string":
            element_type = IrType("named", "u8")
            array_size = None
        else:
            raise _lowering_error(
                self.source_path,
                expression.object,
                f"value of type '{collection_type}' cannot be indexed",
            )

        constant_index = _integer_constant(expression.index)
        if (
            constant_index is not None
            and array_size is not None
            and not 0 <= constant_index < array_size
        ):
            raise _lowering_error(
                self.source_path,
                expression.index,
                f"array index {constant_index} is out of range",
            )

        pointer = self._emit(
            "index_ptr",
            [collection, index],
            IrType("ptr", arguments=(element_type,)),
        )
        assert pointer is not None
        return pointer, element_type

    def _find_enum_variant(
        self,
        path_parts: tuple[str, ...],
    ) -> tuple[_EnumTypeInfo, _EnumVariantInfo] | None:
        if len(path_parts) < 2:
            return None
        enum_type = self.enum_types.get("::".join(path_parts[:-1]))
        if enum_type is None:
            enum_type = self.enum_types.get(path_parts[-2])
        if enum_type is None:
            return None
        variant = next(
            (
                item
                for item in enum_type.variants
                if item.name == path_parts[-1]
            ),
            None,
        )
        if variant is None:
            return None
        return enum_type, variant

    def _lower_enum_variant(
        self,
        enum_type: _EnumTypeInfo,
        variant: _EnumVariantInfo,
        arguments: list[ast.Expression],
        node: object,
    ) -> IrValue:
        if enum_type.type_parameters:
            raise _lowering_error(
                self.source_path,
                node,
                f"generic enum '{enum_type.name}' is not supported by IR lowering",
            )
        if len(arguments) != len(variant.fields):
            raise _lowering_error(
                self.source_path,
                node,
                f"enum variant '{enum_type.name}::{variant.name}' expects "
                f"{len(variant.fields)} payload values, got {len(arguments)}",
            )

        values = []
        for argument, field_type in zip(arguments, variant.fields):
            value = self._lower_expression(argument)
            if value is None:
                raise _lowering_error(
                    self.source_path,
                    argument,
                    "void expression cannot initialize an enum payload",
                )
            values.append(self._coerce(value, field_type, argument))

        if not enum_type.has_payload:
            result = self._emit(
                "const",
                [str(variant.tag)],
                IrType("named", enum_type.name),
            )
        else:
            result = self._emit(
                "make_enum",
                [str(variant.tag), str(variant.index), *values],
                IrType("named", enum_type.name),
            )
        assert result is not None
        return result


class _GenericSpecializer:
    def __init__(
        self,
        module: IrModule,
        module_signatures: dict[str, dict[str, _FunctionSignature]],
        module_composite_types: dict[str, dict[str, _CompositeTypeInfo]],
        module_enum_types: dict[str, dict[str, _EnumTypeInfo]],
        methods: list[_FunctionSignature],
    ) -> None:
        self.module = module
        self.module_signatures = module_signatures
        self.module_composite_types = module_composite_types
        self.module_enum_types = module_enum_types
        self.method_signatures = {
            id(signature.declaration): signature for signature in methods
        }
        self.cache: dict[
            tuple[str, tuple[IrType, ...]],
            _FunctionSignature,
        ] = {}

    def instantiate(
        self,
        template: _FunctionSignature,
        arguments: list[IrValue],
        node: object,
        fixed_substitutions: dict[str, IrType] | None = None,
    ) -> _FunctionSignature:
        substitutions = dict(fixed_substitutions or {})
        type_parameters = set(template.type_parameters) - substitutions.keys()
        for parameter_type, argument in zip(
            template.parameter_types,
            arguments,
        ):
            self._unify(
                parameter_type,
                argument.type,
                type_parameters,
                substitutions,
                template,
                node,
            )

        missing = [
            name for name in template.type_parameters if name not in substitutions
        ]
        if missing:
            raise _lowering_error(
                template.source_path,
                node,
                f"cannot infer generic type parameter(s) "
                f"{', '.join(missing)} for function "
                f"'{template.declaration.name}'",
            )

        type_arguments = tuple(
            substitutions[name] for name in template.type_parameters
        )
        cache_key = (template.ir_name, type_arguments)
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached

        specialization_name = self._specialization_name(
            template.ir_name,
            type_arguments,
        )
        specialized = _FunctionSignature(
            declaration=template.declaration,
            ir_name=specialization_name,
            parameters=template.parameters,
            parameter_types=tuple(
                _substitute_ir_type(parameter_type, substitutions)
                for parameter_type in template.parameter_types
            ),
            return_type=_substitute_ir_type(
                template.return_type,
                substitutions,
            ),
            minimum_arguments=template.minimum_arguments,
            module_id=template.module_id,
            source_path=template.source_path,
            type_substitutions=tuple(
                (dict(template.type_substitutions) | substitutions).items()
            ),
            external_name=template.external_name,
            link_library=template.link_library,
            link_kind=template.link_kind,
            has_receiver=template.has_receiver,
            owner_type_parameters=template.owner_type_parameters,
        )
        self.cache[cache_key] = specialized

        parameter_values = [
            IrValue(type_, f"%{parameter.name}")
            for parameter, type_ in zip(
                specialized.parameters,
                specialized.parameter_types,
            )
        ]
        function = IrFunction(
            specialized.ir_name,
            parameter_values,
            specialized.return_type,
            [IrBlock("entry")]
            if specialized.declaration.body is not None
            else [],
            external_name=specialized.external_name,
            link_library=specialized.link_library,
            link_kind=specialized.link_kind,
            is_generic_external=(
                specialized.declaration.body is None
                and bool(template.type_parameters)
            ),
        )
        self.module.add_function(function)

        if specialized.declaration.body is not None:
            signatures = self.module_signatures.get(specialized.module_id)
            if signatures is None:
                raise _lowering_error(
                    specialized.source_path,
                    node,
                    f"no function signatures registered for module "
                    f"'{specialized.module_id}'",
                )
            body_lowerer = _FunctionLowerer(
                specialized.source_path,
                specialized,
                signatures,
                function,
                generic_specializer=self,
                composite_types=self.module_composite_types.get(
                    specialized.module_id,
                    {},
                ),
                enum_types=self.module_enum_types.get(
                    specialized.module_id,
                    {},
                ),
            )
            body_lowerer.lower_function_body(specialized.declaration.body)

        return specialized

    @classmethod
    def _unify(
        cls,
        template_type: IrType,
        actual_type: IrType,
        type_parameters: set[str],
        substitutions: dict[str, IrType],
        signature: _FunctionSignature,
        node: object,
    ) -> None:
        if (
            template_type.kind == "named"
            and template_type.name in type_parameters
            and not template_type.arguments
        ):
            previous = substitutions.get(template_type.name)
            if previous is not None and previous != actual_type:
                raise _lowering_error(
                    signature.source_path,
                    node,
                    f"generic type parameter '{template_type.name}' in "
                    f"'{signature.declaration.name}' was inferred as both "
                    f"'{previous}' and '{actual_type}'",
                )
            substitutions[template_type.name] = actual_type
            return

        if template_type.kind != actual_type.kind:
            return
        same_name = _same_ir_type_name(
            template_type.name,
            actual_type.name,
        )
        if template_type.kind == "named" and not same_name:
            return
        if len(template_type.arguments) != len(actual_type.arguments):
            return
        for expected, actual in zip(
            template_type.arguments,
            actual_type.arguments,
        ):
            cls._unify(
                expected,
                actual,
                type_parameters,
                substitutions,
                signature,
                node,
            )

    @staticmethod
    def _specialization_name(
        base_name: str,
        type_arguments: tuple[IrType, ...],
    ) -> str:
        encoded_arguments = []
        for type_argument in type_arguments:
            encoded = str(type_argument).encode("utf-8")
            encoded_arguments.append(f"{len(encoded)}_{encoded.hex()}")
        return f"{base_name}__{'__'.join(encoded_arguments)}"


def _substitute_ir_type(
    type_: IrType,
    substitutions: dict[str, IrType],
) -> IrType:
    if (
        type_.kind == "named"
        and type_.name in substitutions
        and not type_.arguments
    ):
        return substitutions[type_.name]
    return IrType(
        type_.kind,
        type_.name,
        tuple(
            _substitute_ir_type(argument, substitutions)
            for argument in type_.arguments
        ),
        size=type_.size,
    )
