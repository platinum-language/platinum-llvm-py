from platinum.parser.ast.expression import Expression
from platinum.parser.ast.block_statement import BlockStatement
from platinum.parser.ast.declare_function_statement import FuncParams
from platinum.parser.ast.type import Type


class LambdaExpression(Expression):
    """An anonymous function value: ``func(x: i32) -> i32 { return x + 1; }``.

    Functions are first-class: a lambda can be stored in a variable, passed
    as an argument, or returned from another function.

    Example:
        ``func(x: i32) -> i32 { return x + 1; }`` parses to a ``LambdaExpression``
        whose body holds a single ``ReturnStatement``.
    """

    name: str
    parameters: FuncParams
    return_type: Type | None
    body: BlockStatement

    def __init__(
        self,
        parameters: FuncParams,
        return_type: Type | None,
        body: BlockStatement,
        name: str = "",
    ) -> None:
        self.name = name
        self.parameters = parameters
        self.return_type = return_type
        self.body = body

    def __str__(self) -> str:
        header = "func"
        if self.name:
            header += f" {self.name}"
        params = ", ".join(
            f"{arg.name}: {arg.type}" for arg in self.parameters.positional
        ) + ", ".join(
            f"{arg.name}: {arg.type} = {arg.default_value}" for arg in self.parameters.default
        )
        header += f"({params})"
        if self.return_type is not None:
            header += f" -> {self.return_type}"
        return f"{header} {self.body}"
