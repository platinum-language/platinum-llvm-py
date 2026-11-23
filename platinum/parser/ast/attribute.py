from platinum.parser.ast.node import Node
from platinum.parser.ast.name_path import NamePath
from platinum.parser.ast.expression import Expression


class Attribute(Node):
    """A Rust-style macro attribute such as ``@derive(Debug, Clone)``.

    Examples:
        ``@inline`` parses to ``Attribute(NamePath(("inline",)))`` with no arguments.
        ``@derive(Debug)`` parses to ``Attribute(NamePath(("derive",)), [NameExpression(Debug)])``.
    """

    name: NamePath
    arguments: list[Expression]

    def __init__(self, name: NamePath, arguments: list[Expression] | None = None) -> None:
        self.name = name
        self.arguments = arguments if arguments is not None else []

    def __str__(self) -> str:
        text = f"@{self.name}"
        if self.arguments:
            text += "(" + ", ".join(str(argument) for argument in self.arguments) + ")"
        return text
