from platinum.parser.ast.statement import Statement
from platinum.parser.ast.declare_function_statement import DeclareFunctionStatement


class InterfaceStatement(Statement):
    """``interface Name { func sig(...); ... }`` — method signatures only, no bodies.

    Example:
        ``interface Shape { func area() -> f64; }`` -> one method with ``body=None``.
    """

    name: str
    methods: list[DeclareFunctionStatement]

    def __init__(self, name: str, methods: list[DeclareFunctionStatement] | None = None) -> None:
        self.name = name
        self.methods = methods if methods is not None else []

    def __str__(self) -> str:
        methods = "\n".join(str(method) for method in self.methods)
        return f"interface {self.name} {{\n{methods}\n}}"
