from platinum.parser.ast.statement import Statement
from platinum.parser.ast.type import Type
from platinum.parser.ast.expression import Expression


class VariableDeclarationStatement(Statement):
    """``let``/``const``/``mut`` declaration; also used for class fields.

    Examples:
        ``let x: i32 = 42;`` — typed with initializer.
        ``const PI: f64 = 3.14f64;`` — constant.
        ``mut counter = 0;`` — type inferred from the initializer.
        ``priv let secret: i32;`` — private field inside a class.
    """

    keyword: str
    name: str
    var_type: Type | None
    initializer: Expression | None

    def __init__(
        self,
        keyword: str,
        name: str,
        var_type: Type | None = None,
        initializer: Expression | None = None,
    ) -> None:
        self.keyword = keyword
        self.name = name
        self.var_type = var_type
        self.initializer = initializer

    def __str__(self) -> str:
        parts = f"{self.keyword} {self.name}"
        if self.var_type is not None:
            parts += f": {self.var_type}"
        if self.initializer is not None:
            parts += f" = {self.initializer}"
        return parts + ";"
