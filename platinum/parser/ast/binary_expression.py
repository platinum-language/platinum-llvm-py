from enum import Enum

from platinum.parser.ast.expression import Expression

class BinaryOperator(Enum):
    ADDITION = "+"
    SUBTRACTION = "-"
    MULTIPLICATION = "*"
    DIVISION = "/"
    REMAINDER = "%"
    EQUAL = "=="
    NOT_EQUAL = "!="
    LESS = "<"
    LESS_EQUAL = "<="
    GREATER = ">"
    GREATER_EQUAL = ">="
    BITWISE_AND = "&"
    BITWISE_OR = "|"
    BITWISE_XOR = "^"
    LOGIC_AND = "&&"
    LOGIC_OR = "||"
    SHIFT_LEFT = "<<"
    SHIFT_RIGHT = ">>"
    SHIFT_RIGHT_UNSIGNED = ">>>"
    
    def __str__(self) -> str:
        return self.value    

class BinaryExpression(Expression):
    """A binary operation: arithmetic, comparison, logic, bitwise, or shift.

    Examples:
        ``1 + 2`` -> ``BinaryExpression(1, 2, ADDITION)``, prints as ``(1 + 2)``.
        ``a && b || c`` -> nested ``BinaryExpression`` with ``LOGIC_AND`` inside ``LOGIC_OR``.
        ``1 << 4`` -> ``SHIFT_LEFT``.
    """

    left: Expression
    right: Expression
    operator: BinaryOperator

    def __init__(self, left: Expression, right: Expression, operator: BinaryOperator) -> None:
        self.left = left
        self.right = right
        self.operator = operator

    def __str__(self) -> str:
        return f"({self.left} {self.operator} {self.right})"
