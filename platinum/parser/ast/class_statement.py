from platinum.parser.ast.statement import Statement
from platinum.parser.ast.block_statement import BlockStatement
from platinum.parser.ast.name_path import NamePath


class ClassStatement(Statement):
    """A class declaration with optional inheritance and generic parameters.

    Examples:
        ``class Shape { ... }`` — plain class.
        ``pub class Circle : Shape { ... }`` — public class inheriting ``Shape``.
        ``class Box<T> : Container<T> { ... }`` — generic class with generic base.
        Members inside the body are ``DeclareFunctionStatement`` (methods) or
        ``VariableDeclarationStatement`` (fields), each with its own
        ``visibility`` (``pub``/``priv``/``prot``) and attributes.
    """

    name: str
    body: BlockStatement
    base: NamePath | None
    base_arguments: tuple
    type_parameters: tuple[str, ...]

    def __init__(
        self,
        name: str,
        body: BlockStatement,
        base: NamePath | None = None,
        type_parameters: tuple[str, ...] = (),
        base_arguments: tuple = (),
    ) -> None:
        self.name = name
        self.body = body
        self.base = base
        self.base_arguments = tuple(base_arguments)
        self.type_parameters = tuple(type_parameters)

    def __str__(self) -> str:
        header = "class " + self.name
        if self.type_parameters:
            header += "<" + ", ".join(self.type_parameters) + ">"
        if self.base is not None:
            base_text = str(self.base)
            if self.base_arguments:
                base_text += "<" + ", ".join(str(a) for a in self.base_arguments) + ">"
            header += f" : {base_text}"
        return f"{header} {self.body}"
