from enum import Enum

from platinum.parser.ast.expression import Expression


class AssignmentOperator(Enum):
    ASSIGN = "="
    ADD_ASSIGN = "+="
    SUBTRACT_ASSIGN = "-="
    MULTIPLY_ASSIGN = "*="
    DIVIDE_ASSIGN = "/="
    REMAINDER_ASSIGN = "%="
    BITWISE_AND_ASSIGN = "&="
    BITWISE_OR_ASSIGN = "|="
    BITWISE_XOR_ASSIGN = "^="
    SHIFT_LEFT_ASSIGN = "<<="
    SHIFT_RIGHT_ASSIGN = ">>="
    SHIFT_RIGHT_UNSIGNED_ASSIGN = ">>>="

    def __str__(self) -> str:
        return self.value


class AssignmentExpression(Expression):
    """An assignment, right-associative and lowest precedence.

    Examples:
        ``x = 5`` -> ``ASSIGN``; ``x += 1`` -> ``ADD_ASSIGN``;
        ``a = b = 1`` nests: ``a = (b = 1)``.
    """

    target: Expression
    operator: AssignmentOperator
    value: Expression

    def __init__(self, target: Expression, operator: AssignmentOperator, value: Expression) -> None:
        self.target = target
        self.operator = operator
        self.value = value

    def __str__(self) -> str:
        return f"({self.target} {self.operator} {self.value})"
