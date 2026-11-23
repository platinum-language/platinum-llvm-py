from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.block_statement import BlockStatement


class IfStatement(Statement):
    """``if condition then_branch else else_branch``.

    Branches may be a block ``{ ... }`` or a single statement:

    Examples:
        ``if x > 0 { return 1; } else { return 0; }``
        ``if x > 0 return 1; else return 0;``
        ``if a { ... } else if b { ... } else { ... }`` — else-if chains,
        where ``else_branch`` is another ``IfStatement``.
    """

    condition: Expression
    then_branch: Statement
    else_branch: Statement | None

    def __init__(
        self,
        condition: Expression,
        then_branch: Statement,
        else_branch: Statement | None = None,
    ) -> None:
        self.condition = condition
        self.then_branch = then_branch
        self.else_branch = else_branch

    def __str__(self) -> str:
        result = f"if {self.condition} {self.then_branch}"
        if self.else_branch is not None:
            result += f" else {self.else_branch}"
        return result
