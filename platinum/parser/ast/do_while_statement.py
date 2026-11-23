from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.block_statement import BlockStatement


class DoWhileStatement(Statement):
    """``do body while condition;`` — body runs at least once; block or single statement.

    Example:
        ``do x = x - 1; while x > 0;``
    """

    body: Statement
    condition: Expression
    label: str | None

    def __init__(self, body: Statement, condition: Expression, label: str | None = None) -> None:
        self.body = body
        self.condition = condition
        self.label = label

    def __str__(self) -> str:
        label = f"'{self.label} " if self.label is not None else ""
        return f"{label}do {self.body} while {self.condition};"
