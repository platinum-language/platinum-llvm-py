"""Conditional-compilation configuration and attribute evaluation."""

from __future__ import annotations

import platform
import re
import sys
from collections.abc import Iterable

from platinum.lexer import TokenKind
from platinum.parser.ast import (
    AssignmentExpression,
    AssignmentOperator,
    Attribute,
    BlockStatement,
    CallExpression,
    Expression,
    LiteralExpression,
    ModuleStatement,
    NameExpression,
    NamePath,
    Node,
    Statement,
)


_CFG_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLATFORM_FLAGS = frozenset({"windows", "linux", "macos"})
_TARGET_KEYS = frozenset(
    {"target_os", "target_arch", "target_env", "target_vendor", "target_family"}
)


class CfgError(ValueError):
    """An invalid conditional-compilation attribute."""

    def __init__(self, message: str, node: Node | None = None) -> None:
        super().__init__(message)
        self.node = node


def parse_cfg_option(value: str) -> str:
    """Validate and normalize one ``--cfg`` option."""
    value = value.strip()
    if not value:
        raise ValueError("configuration option cannot be empty")

    if "=" not in value:
        if not _CFG_NAME.fullmatch(value):
            raise ValueError(f"invalid configuration flag '{value}'")
        return value

    name, cfg_value = (part.strip() for part in value.split("=", 1))
    if not _CFG_NAME.fullmatch(name):
        raise ValueError(f"invalid configuration key '{name}'")
    if (
        len(cfg_value) >= 2
        and cfg_value[0] == cfg_value[-1]
        and cfg_value[0] in ("'", '"')
    ):
        cfg_value = cfg_value[1:-1]
    if not cfg_value:
        raise ValueError(f"configuration value for '{name}' cannot be empty")
    return f"{name}={cfg_value}"


def default_cfg_options() -> frozenset[str]:
    """Return host target flags available to ``@cfg`` by default."""
    system = platform.system().lower()
    if system == "windows":
        target_os = "windows"
    elif system == "darwin":
        target_os = "macos"
    elif system == "linux":
        target_os = "linux"
    else:
        target_os = system or sys.platform

    machine = platform.machine().lower()
    target_arch = {
        "amd64": "x86_64",
        "arm64": "aarch64",
    }.get(machine, machine)
    options = {
        target_os,
        f"target_os={target_os}",
        f"target_arch={target_arch}",
        target_arch,
    }
    if target_os in ("linux", "macos"):
        options.update(("unix", "target_family=unix"))
    elif target_os == "windows":
        options.add("target_family=windows")
    return frozenset(options)


def normalize_cfg_options(values: Iterable[str] = ()) -> frozenset[str]:
    """Combine host target flags with user-specified ``--cfg`` options."""
    options = set(default_cfg_options())
    for raw_value in values:
        value = parse_cfg_option(raw_value)
        if "=" not in value:
            options.add(value)
            continue
        key, cfg_value = value.split("=", 1)
        if key in _TARGET_KEYS:
            previous_values = {
                option.split("=", 1)[1]
                for option in options
                if option.startswith(f"{key}=")
            }
            options = {
                option
                for option in options
                if not option.startswith(f"{key}=")
            }
            if key == "target_arch":
                options.difference_update(previous_values)
        options.add(value)
        if key == "target_os":
            options.difference_update(_PLATFORM_FLAGS | {"unix"})
            options = {
                option
                for option in options
                if not option.startswith("target_family=")
            }
            options.add(cfg_value)
            if cfg_value in ("linux", "macos"):
                options.add("unix")
                options.add("target_family=unix")
            elif cfg_value == "windows":
                options.add("target_family=windows")
        elif key == "target_arch":
            options.add(cfg_value)
        elif key == "target_family":
            options.difference_update({"unix", "windows"})
            if cfg_value in ("unix", "windows"):
                options.add(cfg_value)
    return frozenset(options)


def _eval_condition(
    expression: Expression,
    options: frozenset[str],
    node: Node,
) -> bool:
    if isinstance(expression, NameExpression):
        if len(expression.path.parts) != 1:
            raise CfgError("@cfg flags must be simple names", node)
        return expression.path.parts[0] in options

    if isinstance(expression, AssignmentExpression):
        if expression.operator is not AssignmentOperator.ASSIGN:
            raise CfgError("@cfg key-value conditions require '='", node)
        if (
            not isinstance(expression.target, NameExpression)
            or len(expression.target.path.parts) != 1
        ):
            raise CfgError("@cfg keys must be simple names", node)
        if (
            not isinstance(expression.value, LiteralExpression)
            or expression.value.token.kind is not TokenKind.STRING
        ):
            raise CfgError("@cfg values must be string literals", node)
        key = expression.target.path.parts[0]
        value = expression.value.token.value
        return f"{key}={value}" in options

    if isinstance(expression, CallExpression):
        if isinstance(expression.callee, NamePath):
            parts = expression.callee.parts
        elif isinstance(expression.callee, NameExpression):
            parts = expression.callee.path.parts
        else:
            parts = ()
        if len(parts) != 1 or parts[0] not in ("all", "any", "not"):
            raise CfgError(
                "@cfg supports only all(...), any(...), and not(...)",
                node,
            )

        operator = parts[0]
        if operator == "not":
            if len(expression.arguments) != 1:
                raise CfgError("@cfg not(...) requires exactly one condition", node)
            return not _eval_condition(expression.arguments[0], options, node)
        conditions = (
            _eval_condition(argument, options, node)
            for argument in expression.arguments
        )
        return all(conditions) if operator == "all" else any(conditions)

    raise CfgError(
        "@cfg expects a name, key-value condition, or all/any/not expression",
        node,
    )


def cfg_enabled(
    attributes: Iterable[Attribute],
    options: frozenset[str],
) -> bool:
    """Return whether all ``@cfg`` attributes on a node are satisfied."""
    for attribute in attributes:
        if attribute.name.parts != ("cfg",):
            continue
        if len(attribute.arguments) != 1:
            raise CfgError("@cfg expects exactly one condition", attribute)
        if not _eval_condition(attribute.arguments[0], options, attribute):
            return False
    return True


def filter_cfg_node(
    module: ModuleStatement,
    options: frozenset[str],
) -> None:
    """Remove inactive imports and statements before name resolution."""
    module.imports[:] = [
        statement
        for statement in module.imports
        if cfg_enabled(statement.attributes, options)
    ]
    _filter_block(module.statements, options, set())


def _filter_block(
    block: BlockStatement,
    options: frozenset[str],
    visited: set[int],
) -> None:
    active_statements: list[Statement] = []
    for statement in block.statements:
        if not cfg_enabled(statement.attributes, options):
            continue
        active_statements.append(statement)
        _filter_nested_nodes(statement, options, visited)
    block.statements[:] = active_statements


def _filter_nested_nodes(
    node: Node,
    options: frozenset[str],
    visited: set[int],
) -> None:
    if id(node) in visited:
        return
    visited.add(id(node))
    for value in vars(node).values():
        if isinstance(value, BlockStatement):
            _filter_block(value, options, visited)
        elif isinstance(value, Node):
            _filter_nested_nodes(value, options, visited)
        elif isinstance(value, dict):
            for child in value.values():
                if isinstance(child, Node):
                    _filter_nested_nodes(child, options, visited)
        elif isinstance(value, (list, tuple)):
            for child in value:
                if isinstance(child, BlockStatement):
                    _filter_block(child, options, visited)
                elif isinstance(child, Node):
                    _filter_nested_nodes(child, options, visited)
