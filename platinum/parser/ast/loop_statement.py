from platinum.parser.ast.statement import Statement
from platinum.parser.ast.block_statement import BlockStatement


class LoopStatement(Statement):
    """``loop body`` — an infinite loop, breakable via ``break`` or a label.

    Example:
        ``'forever loop { break 'forever; }``
    """

    body: Statement
    label: str | None

    def __init__(self, body: Statement, label: str | None = None) -> None:
        self.body = body
        self.label = label

    def __str__(self) -> str:
        label = f"'{self.label} " if self.label is not None else ""
        return f"{label}loop {self.body}"
