from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.block_statement import BlockStatement


class WhileStatement(Statement):
    """``while condition body`` — body may be a block or a single statement.

    Examples:
        ``while x > 0 { x = x - 1; }`` — block body.
        ``while x > 0 x = x - 1;`` — single-statement body.
        ``'outer while x > 0 { break 'outer; }`` — labeled loop.
    """

    condition: Expression
    body: Statement
    label: str | None

    def __init__(self, condition: Expression, body: Statement, label: str | None = None) -> None:
        self.condition = condition
        self.body = body
        self.label = label

    def __str__(self) -> str:
        label = f"'{self.label} " if self.label is not None else ""
        return f"{label}while {self.condition} {self.body}"
