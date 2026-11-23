from platinum.parser.ast.statement import Statement

class BlockStatement(Statement):
    """A ``{ ... }`` block holding an ordered list of statements.

    Example:
        ``{ let x: i32 = 1; return x; }`` -> ``BlockStatement`` with a
        ``VariableDeclarationStatement`` and a ``ReturnStatement``.
    """

    statements: list[Statement]

    def __init__(self, statements: list[Statement]) -> None:
        self.statements = statements

    def __str__(self) -> str:
        return "{\n" + "\n".join(str(statement) for statement in self.statements) + "\n}"
