from platinum.parser.ast.expression import Expression
from platinum.parser.ast.name_path import NamePath


class NameExpression(Expression):
    """A name reference, possibly a ``::``-path.

    Examples:
        ``x`` -> ``NameExpression(NamePath(("x",)))``.
        ``std::io::stdin`` -> ``NameExpression`` with three parts.
    """

    path: NamePath

    def __init__(self, path: NamePath) -> None:
        self.path = path

    def __str__(self) -> str:
        return str(self.path)
