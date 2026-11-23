from platinum.parser.ast.expression import Expression
from platinum.parser.ast.statement import Statement

class ExpressionStatement(Statement):
    """Any expression followed by ``;`` — calls and assignments included.

    Example:
        ``std::print("hi");`` -> ``ExpressionStatement(CallExpression(...))``.
        ``x = 5;`` -> ``ExpressionStatement(AssignmentExpression(...))``.
    """

    expression: Expression

    def __init__(self, expression: Expression) -> None:
        self.expression = expression

    def __str__(self) -> str:
        return str(self.expression) + ";"
