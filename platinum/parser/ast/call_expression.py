from platinum.parser.ast.expression import Expression
from platinum.parser.ast.name_path import NamePath


class CallExpression(Expression):
    """A function/method call.

    Examples:
        ``print("hi")`` -> ``CallExpression`` with callee ``print`` and one argument.
        ``std::io::read(f, 10)`` -> callee path ``std::io::read``.
        Arguments may themselves be lambdas: ``apply(func(x: i32) -> i32 { return x; }, 1)``.
    """

    callee: NamePath | Expression
    arguments: list[Expression]

    def __init__(
        self,
        callee: NamePath | Expression,
        arguments: list[Expression] | None = None,
    ) -> None:
        self.callee = callee
        self.arguments = arguments if arguments is not None else []

    def __str__(self) -> str:
        args = ", ".join(str(argument) for argument in self.arguments)
        return f"{self.callee}({args})"
