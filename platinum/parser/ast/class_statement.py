from platinum.parser.ast.statement import Statement
from platinum.parser.ast.block_statement import BlockStatement
from platinum.parser.ast.name_path import NamePath


class ClassStatement(Statement):
    """A class declaration with optional multiple inheritance and generic parameters.

    Examples:
        ``class Shape { ... }`` — plain class.
        ``pub class Circle : Shape, ShapeContract { ... }`` — multiple bases.
        ``class Box<T> : Container<T> { ... }`` — generic class with generic base.
        ``class C { let x: i32; func get() -> i32 { return self.x; } }``
        has an implicit ``self`` inside the method.
        Members inside the body are ``DeclareFunctionStatement`` (methods) or
        ``VariableDeclarationStatement`` (fields), each with its own
        ``visibility`` (``pub``/``priv``/``prot``) and attributes.
    """

    name: str
    body: BlockStatement
    bases: list[tuple[NamePath, tuple]]
    # Backward-compatible aliases for code using a single base.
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
        bases: list[tuple[NamePath, tuple]] | None = None,
    ) -> None:
        self.name = name
        self.body = body
        self.base = base
        self.base_arguments = tuple(base_arguments)
        self.type_parameters = tuple(type_parameters)
        if bases is not None:
            self.bases = list(bases)
        elif base is not None:
            self.bases = [(base, tuple(base_arguments))]
        else:
            self.bases = []

    def __str__(self) -> str:
        header = "class " + self.name
        if self.type_parameters:
            header += "<" + ", ".join(self.type_parameters) + ">"
        if self.bases:
            base_texts: list[str] = []
            for base, arguments in self.bases:
                text = str(base)
                if arguments:
                    text += "<" + ", ".join(str(a) for a in arguments) + ">"
                base_texts.append(text)
            header += " : " + ", ".join(base_texts)
        return f"{header} {self.body}"
