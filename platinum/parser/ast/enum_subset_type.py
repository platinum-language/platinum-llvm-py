from platinum.parser.ast.type import Type
from platinum.parser.ast.name_path import NamePath


class EnumSubsetType(Type):
    """A subset of an enum's variants used as a type: ``Color::{Red, Green}``.

    If ``enum Color { Red, Green, Blue }`` is declared, the type
    ``Color::{Red, Green}`` accepts only the ``Red`` and ``Green`` variants.

    Example:
        ``Color::{Red, Green}`` -> ``EnumSubsetType(Color, ("Red", "Green"))``.
    """

    enum_path: NamePath
    variants: tuple[str, ...]

    def __init__(self, enum_path: NamePath, variants) -> None:
        super().__init__(None)
        self.enum_path = enum_path
        self.variants = tuple(variants)

    def __str__(self) -> str:
        return f"{self.enum_path}::{{{', '.join(self.variants)}}}"
