from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.block_statement import BlockStatement


class ForStatement(Statement):
    """C-style ``for init; condition; step body`` — body may be a block or one statement.

    Example:
        ``'scan for (let i: i32 = 0; i < 10; i = i + 1) continue 'scan;``
    """

    init: Statement | None
    condition: Expression | None
    step: Expression | None
    body: Statement
    label: str | None

    def __init__(
        self,
        body: Statement,
        init: Statement | None = None,
        condition: Expression | None = None,
        step: Expression | None = None,
        label: str | None = None,
    ) -> None:
        self.init = init
        self.condition = condition
        self.step = step
        self.body = body
        self.label = label

    def __str__(self) -> str:
        label = f"'{self.label} " if self.label is not None else ""
        init_str = str(self.init).rstrip(";") if self.init is not None else ""
        cond_str = str(self.condition) if self.condition is not None else ""
        step_str = str(self.step) if self.step is not None else ""
        return f"{label}for {init_str}; {cond_str}; {step_str} {self.body}"
