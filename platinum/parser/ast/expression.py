from platinum.parser.ast.node import Node


class Expression(Node):
    """Base class for expressions: literals, names, calls, lambdas, operators.

    Examples:
        ``42`` -> ``LiteralExpression``; ``x`` -> ``NameExpression``;
        ``f(1)`` -> ``CallExpression``; ``func(x: i32) { ... }`` -> ``LambdaExpression``;
        ``1 + 2`` -> ``BinaryExpression``; ``a = 1`` -> ``AssignmentExpression``.
    """
