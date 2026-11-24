from dataclasses import dataclass

from platinum.parser.ast.statement import Statement
from platinum.parser.ast.type import Type


@dataclass
class Field:
    """One struct field: ``name: Type``. Example: ``x: f64`` in ``struct Point``."""

    name: str
    type: Type
    mutable: bool = False


class StructStatement(Statement):
    """``struct Name { field: Type, ... }``.

    Example:
        ``struct Point { x: f64, y: f64 }`` -> two ``Field`` entries.
    """

    name: str
    fields: list[Field]

    def __init__(self, name: str, fields: list[Field] | None = None) -> None:
        self.name = name
        self.fields = fields if fields is not None else []

    def __str__(self) -> str:
        fields = ", ".join(f"{field.name}: {field.type}" for field in self.fields)
        return f"struct {self.name} {{ {fields} }}"
