from platinum.parser.ast.statement import Statement


class ContinueStatement(Statement):
    """A ``continue`` statement, optionally targeting a labeled loop.

    Examples:
        ``continue;`` restarts the innermost loop.
        ``continue outer;`` restarts the loop labeled ``outer``.
    """

    label: str | None

    def __init__(self, label: str | None = None) -> None:
        self.label = label

    def __str__(self) -> str:
        return f"continue {self.label};" if self.label is not None else "continue;"
