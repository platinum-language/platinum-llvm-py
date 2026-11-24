from platinum.parser.ast.expression import Expression
from platinum.parser.ast.name_path import NamePath


class MacroInvocationExpression(Expression):
    """A macro invocation wrapper: ``$name(args...)``.

    The wrapper stays in the AST for later semantic validation, while
    ``expansion`` stores the AST produced by a known built-in macro.
    Unknown macros keep ``expansion=None`` and are diagnosed later.

    Examples:
        ``$print("hi")`` -> wrapper with ``name=print`` and
        ``expansion=CallExpression(debug::print, ["hi"])``.
    """

    name: NamePath
    arguments: list[Expression]
    expansion: Expression | None

    def __init__(
        self,
        name: NamePath,
        arguments: list[Expression] | None = None,
        expansion: Expression | None = None,
    ) -> None:
        self.name = name
        self.arguments = arguments if arguments is not None else []
        self.expansion = expansion

    def __str__(self) -> str:
        args = ", ".join(str(argument) for argument in self.arguments)
        return f"${self.name}({args})"
