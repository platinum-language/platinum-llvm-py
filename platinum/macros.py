"""Built-in macros and the temporary debug printer for Platinum.

The debug printer is intentionally built in for now: later the project can
replace ``$print`` with a user-defined macro/printer written in Platinum.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from platinum.parser.ast import (
    CallExpression,
    Expression,
    MacroCapture,
    MacroDeclarationStatement,
    MacroInvocationExpression,
    MacroPatternRepetition,
    MacroRepetitionExpression,
    MacroRule,
    MacroVariableExpression,
    NamePath,
)


class DebugPrinter:
    """Built-in debug printer exposed as ``$print(...)``.

    It renders values as a space-separated line. A future Platinum stdlib
    implementation can replace this built-in without changing the syntax.
    """

    macro_name = "print"
    callee = NamePath(("debug", "print"))

    def render(self, values: tuple[object, ...]) -> str:
        return " ".join(str(value) for value in values)

    def emit(self, *values: object) -> None:
        print(self.render(tuple(values)))


DEBUG_PRINTER = DebugPrinter()


@dataclass(frozen=True)
class BuiltinMacro:
    """A built-in macro definition."""

    name: str
    description: str
    expand: Callable[[MacroInvocationExpression], Expression]


class MacroRegistry:
    """Registry of built-in and user-defined macros."""

    def __init__(self) -> None:
        self._macros: dict[str, BuiltinMacro] = {}
        self._user_macros: dict[str, MacroDeclarationStatement] = {}

    def register(self, macro: BuiltinMacro) -> None:
        self._macros[macro.name] = macro

    def register_user(self, declaration: MacroDeclarationStatement) -> None:
        self._user_macros[declaration.name] = declaration

    def register_user_alias(self, alias: str, declaration: MacroDeclarationStatement) -> None:
        self._user_macros[alias] = declaration

    def get(self, name: str) -> BuiltinMacro | None:
        return self._macros.get(name)

    def get_user(self, name: str) -> MacroDeclarationStatement | None:
        return self._user_macros.get(name)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._macros))

    def user_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._user_macros))

    def expand(self, invocation: MacroInvocationExpression) -> Expression | None:
        name = "::".join(invocation.name.parts)
        macro = self.get(name)
        if macro is not None:
            return macro.expand(invocation)
        user = self.get_user(invocation.name.parts[-1])
        if user is None:
            return None
        for rule in user.rules:
            bindings = _match_pattern(rule.pattern, invocation.arguments)
            if bindings is not None:
                return _expand_rule(rule, bindings)
        return None


def _expand_print(invocation: MacroInvocationExpression) -> Expression:
    """Expand `$print(args...)` to a built-in debug printer call."""

    return CallExpression(DEBUG_PRINTER.callee, list(invocation.arguments))


def default_macro_registry() -> MacroRegistry:
    registry = MacroRegistry()
    registry.register(
        BuiltinMacro(
            name="print",
            description="Built-in debug printer; later replaceable by a Platinum-implemented print.",
            expand=_expand_print,
        )
    )
    return registry


BUILTIN_MACROS = default_macro_registry()


def _match_pattern(pattern: list, arguments: list[Expression]) -> dict[str, object] | None:
    """Match a small macro pattern against invocation arguments.

    Supports `$x:expr` captures and one variadic `$(...),*` repetition.
    """

    if len(pattern) == 1 and isinstance(pattern[0], MacroPatternRepetition):
        rep = pattern[0]
        if len(rep.elements) == 1 and isinstance(rep.elements[0], MacroCapture):
            capture = rep.elements[0]
            if rep.operator == "+" and not arguments:
                return None
            return {capture.name: list(arguments)}
        return None
    if len(pattern) != len(arguments):
        return None
    bindings: dict[str, object] = {}
    for element, argument in zip(pattern, arguments):
        if not isinstance(element, MacroCapture):
            return None
        bindings[element.name] = argument
    return bindings


def _expand_node(node, bindings: dict[str, object]):
    import copy

    if isinstance(node, MacroVariableExpression):
        return bindings.get(node.name, node)
    if isinstance(node, MacroRepetitionExpression):
        return node
    if isinstance(node, MacroInvocationExpression) and node.expansion is not None:
        expanded = _expand_node(node.expansion, bindings)
        if isinstance(expanded, CallExpression):
            expanded.arguments = _expand_list(node.arguments, bindings)
        return expanded
    clone = copy.copy(node)
    for key, value in list(vars(clone).items()):
        if isinstance(value, list):
            setattr(clone, key, _expand_list(value, bindings))
        elif hasattr(value, "__dict__"):
            setattr(clone, key, _expand_node(value, bindings))
    return clone


def _expand_list(items: list, bindings: dict[str, object]) -> list:
    expanded: list = []
    for item in items:
        if isinstance(item, MacroRepetitionExpression):
            for element in item.elements:
                if isinstance(element, MacroVariableExpression) and isinstance(bindings.get(element.name), list):
                    expanded.extend(bindings[element.name])
                else:
                    expanded.append(_expand_node(element, bindings))
        else:
            expanded.append(_expand_node(item, bindings))
    return expanded


def _expand_rule(rule: MacroRule, bindings: dict[str, object]) -> Expression:
    expanded_body = _expand_node(rule.body, bindings)
    if hasattr(expanded_body, "statements") and len(expanded_body.statements) == 1:
        statement = expanded_body.statements[0]
        if hasattr(statement, "expression"):
            return statement.expression
    return expanded_body
