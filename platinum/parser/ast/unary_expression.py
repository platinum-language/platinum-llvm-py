from enum import Enum

from platinum.parser.ast.expression import Expression

class UnaryOperator(Enum):
    BITWISE_NOT = "~"
    LOGIC_NOT = "!"
    NEGATION = "-"
    POSITIVE = "+"
    POINTER_DEREFERENCE = "*"
    POINTER_ADDRESS = "&"
        
    def __str__(self) -> str:
        return self.value    

class UnaryExpression(Expression):
    """A unary operation applied to one operand.

    Examples:
        ``-x`` -> ``NEGATION``; ``!flag`` -> ``LOGIC_NOT``; ``~bits`` -> ``BITWISE_NOT``;
        ``*ptr`` -> ``POINTER_DEREFERENCE``; ``&x`` -> ``POINTER_ADDRESS``.
        Prints as ``(- x)``.
    """

    operator: UnaryOperator
    operand: Expression

    def __init__(self, operand: Expression, operator: UnaryOperator) -> None:
        self.operand = operand
        self.operator = operator

    def __str__(self) -> str:
        return f"({self.operator} {self.operand})"
