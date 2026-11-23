from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression


class ReturnStatement(Statement):
    """``return;`` or ``return expr;``.

    Examples:
        ``return 0;`` -> ``value`` is a ``LiteralExpression``.
        ``return;`` -> ``value`` is ``None``.
    """

    value: Expression | None

    def __init__(self, value: Expression | None = None) -> None:
        self.value = value

    def __str__(self) -> str:
        if self.value is not None:
            return f"return {self.value};"
        return "return;"
