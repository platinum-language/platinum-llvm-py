from platinum.parser.ast.name_path import NamePath


class Type:
    """A named type, optionally with generic arguments.

    Examples:
        ``i32`` parses to ``Type(NamePath(("i32",)))``.
        ``Vec<i32>`` parses to ``Type(NamePath(("Vec",)), (Type(i32),))``.
        ``Map<std::string, Vec<i32>>`` nests generic arguments recursively.
    """

    name_path: NamePath | None
    arguments: tuple["Type", ...]

    def __init__(self, name_path: NamePath | None, arguments: tuple["Type", ...] = ()) -> None:
        self.name_path = name_path
        self.arguments = tuple(arguments)

    def __str__(self) -> str:
        if self.name_path is None:
            return "Type(?)"
        text = str(self.name_path)
        if self.arguments:
            text += "<" + ", ".join(str(argument) for argument in self.arguments) + ">"
        return text


class TupleType(Type):
    """A tuple type such as ``(i32, f64, bool)`` (not a Python-style tuple value).

    Example:
        ``(i32, f64)`` parses to ``TupleType((Type(i32), Type(f64)))``.
    """

    elements: tuple[Type, ...]

    def __init__(self, elements) -> None:
        super().__init__(None)
        self.elements = tuple(elements)

    def __str__(self) -> str:
        return "(" + ", ".join(str(element) for element in self.elements) + ")"


class FuncType(Type):
    """A function type usable as a value annotation: ``func(i32, i32) -> i32``.

    Example:
        ``func(i32) -> i32`` parses to ``FuncType((Type(i32),), Type(i32))``.
    """

    params: tuple[Type, ...]
    return_type: Type | None

    def __init__(self, params, return_type: Type | None = None) -> None:
        super().__init__(None)
        self.params = tuple(params)
        self.return_type = return_type

    def __str__(self) -> str:
        text = "func(" + ", ".join(str(param) for param in self.params) + ")"
        if self.return_type is not None:
            text += f" -> {self.return_type}"
        return text
