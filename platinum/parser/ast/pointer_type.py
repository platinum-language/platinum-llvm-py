from platinum.parser.ast.type import Type


class PointerType(Type):
    """A built-in raw pointer type: ``*T`` points to a ``T``.

    Examples:
        ``*i32`` -> ``PointerType(i32)``.
        ``*Vec<u8>`` -> pointer to a generic type.
        ``**i32`` -> pointer to pointer (nests via ``pointee``).
    """

    pointee: Type

    def __init__(self, pointee: Type) -> None:
        super().__init__(None)
        self.pointee = pointee

    def __str__(self) -> str:
        return f"*{self.pointee}"


class ReferenceType(Type):
    """A built-in reference type: ``&T`` borrows a ``T``.

    Examples:
        ``&std::string`` -> ``ReferenceType(std::string)``.
        ``&mut`` is not special-cased; use ``&(T)`` or a union if needed.
    """

    referenced: Type

    def __init__(self, referenced: Type) -> None:
        super().__init__(None)
        self.referenced = referenced

    def __str__(self) -> str:
        return f"&{self.referenced}"
