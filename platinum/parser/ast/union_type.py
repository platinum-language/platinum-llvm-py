from platinum.parser.ast.type import Type


class UnionType(Type):
    """A union type: ``A | B | C`` — the value may be any of the alternatives.

    Examples:
        ``i32 | f64`` -> ``UnionType((i32, f64))``, prints as ``i32 | f64``.
        ``*i32 | null`` -> union of a pointer and null (an optional pointer).
        ``Color::{Red, Green} | Unit`` -> union of an enum subset and a variant.
    """

    alternatives: tuple[Type, ...]

    def __init__(self, alternatives) -> None:
        super().__init__(None)
        self.alternatives = tuple(alternatives)

    def __str__(self) -> str:
        return " | ".join(str(alternative) for alternative in self.alternatives)
