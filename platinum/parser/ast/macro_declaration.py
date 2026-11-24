from platinum.parser.ast.expression import Expression
from platinum.parser.ast.statement import Statement
from platinum.parser.ast.block_statement import BlockStatement
from platinum.parser.ast.node import Node


class MacroCapture(Node):
    """One macro pattern capture: `$name:fragment`."""

    def __init__(self, name: str, fragment: str = "expr") -> None:
        self.name = name
        self.fragment = fragment

    def __str__(self) -> str:
        return f"${self.name}:{self.fragment}"


class MacroPatternRepetition(Node):
    """Pattern repetition: `$(...)*`, `$(...),+`, `$(...)?`.

    Example:
        `$($x:expr),*` -> one `MacroCapture("x", "expr")` inside a repetition
        with separator `","` and operator `"*"`.
    """

    def __init__(self, elements: list, separator: str | None, operator: str) -> None:
        self.elements = list(elements)
        self.separator = separator
        self.operator = operator

    def __str__(self) -> str:
        inner = ", ".join(str(item) for item in self.elements)
        sep = self.separator or ""
        return f"$({inner}){sep}{self.operator}"


class MacroRule(Node):
    """One macro rule: pattern => expansion body."""

    def __init__(self, pattern: list, body: BlockStatement) -> None:
        self.pattern = list(pattern)
        self.body = body

    def __str__(self) -> str:
        return f"({', '.join(str(item) for item in self.pattern)}) => {self.body}"


class MacroDeclarationStatement(Statement):
    """A user macro declaration: `macro name(pattern) { expansion }`.

    Examples:
        `macro log($($v:expr),*) { $print($($v),*); }`
        `macro pair($a:expr, $b:expr) { $print($a, $b); }`
    """

    def __init__(self, name: str, rules: list[MacroRule] | None = None) -> None:
        self.name = name
        self.rules = rules if rules is not None else []

    def __str__(self) -> str:
        return f"macro {self.name} {{ {' '.join(str(rule) for rule in self.rules)} }}"


class MacroVariableExpression(Expression):
    """A captured macro variable used inside an expansion body: `$x`."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __str__(self) -> str:
        return f"${self.name}"


class MacroRepetitionExpression(Expression):
    """Repetition inside an expansion body: `$($x),*`."""

    def __init__(self, elements: list, separator: str | None, operator: str) -> None:
        self.elements = list(elements)
        self.separator = separator
        self.operator = operator

    def __str__(self) -> str:
        inner = ", ".join(str(item) for item in self.elements)
        sep = self.separator or ""
        return f"$({inner}){sep}{self.operator}"
