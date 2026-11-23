from platinum.parser.ast.expression import Expression

class TernaryExpression(Expression):
    """``condition ? true_expr : false_expr`` — right-associative.

    Example:
        ``x > 0 ? 1 : 0`` parses to ``TernaryExpression`` and prints as
        ``((x > 0) ? 1 : 0)``. Chained ``a ? b : c ? d : e`` nests on the right.
    """

    condition: Expression
    true_expr: Expression
    false_expr: Expression

    def __init__(self, condition: Expression, true_expr: Expression, false_expr: Expression) -> None:
        self.condition = condition
        self.true_expr = true_expr
        self.false_expr = false_expr

    def __str__(self) -> str:
        return f"({self.condition} ? {self.true_expr} : {self.false_expr})"
