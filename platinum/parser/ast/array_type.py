from platinum.parser.ast.type import Type
from platinum.parser.ast.expression import Expression


class ArrayType(Type):
    """An array/slice type: ``[T]`` (slice) or ``[T; N]`` (fixed-size array).

    Examples:
        ``[i32]`` -> ``ArrayType(i32, size=None)`` — dynamically sized.
        ``[u8; 256]`` -> ``ArrayType(u8, size=256)`` — fixed 256 bytes.
    """

    element: Type
    size: Expression | None

    def __init__(self, element: Type, size: Expression | None = None) -> None:
        super().__init__(None)
        self.element = element
        self.size = size

    def __str__(self) -> str:
        if self.size is not None:
            return f"[{self.element}; {self.size}]"
        return f"[{self.element}]"
