from platinum.parser.ast.expression import Expression
from platinum.lexer.tokens import Token

class LiteralExpression(Expression):
    """A literal value: integer, float, string, char, byte, bool, or null.

    Examples:
        ``42`` -> ``LiteralExpression`` with ``INTEGER`` token ``"42"``.
        ``"hi"`` -> ``STRING`` token whose value is the decoded ``hi``.
        ``true`` -> ``BOOLEAN``; ``null`` -> ``NULL``; ``'a'`` -> ``CHAR``;
        ``b'a'`` -> ``BYTE``.
    """

    token: Token

    def __init__(self, token: Token) -> None:
        self.token = token

    def __str__(self) -> str:
        return str(self.token)
