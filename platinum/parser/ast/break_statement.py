from platinum.parser.ast.statement import Statement


class BreakStatement(Statement):
    """A ``break`` statement, optionally targeting a labeled loop.

    Examples:
        ``break;`` exits the innermost loop.
        ``break outer;`` exits the loop labeled ``outer``.
    """

    label: str | None

    def __init__(self, label: str | None = None) -> None:
        self.label = label

    def __str__(self) -> str:
        return f"break {self.label};" if self.label is not None else "break;"
