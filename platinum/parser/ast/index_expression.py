from platinum.parser.ast.expression import Expression


class IndexExpression(Expression):
    """An indexed access: ``array[index]``."""

    object: Expression
    index: Expression

    def __init__(self, object: Expression, index: Expression) -> None:
        self.object = object
        self.index = index

    def __str__(self) -> str:
        return f"{self.object}[{self.index}]"
