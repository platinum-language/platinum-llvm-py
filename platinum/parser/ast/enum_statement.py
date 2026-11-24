from dataclasses import dataclass, field

from platinum.parser.ast.statement import Statement
from platinum.parser.ast.type import Type
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.name_path import NamePath


@dataclass
class EnumVariant:
    """One enum variant: plain (``Unit``), with payload (``Circle(f64)``,
    Rust/Java style) or with an explicit discriminant (``Red = 1``)."""

    name: str
    fields: list[Type] = field(default_factory=list)
    value: Expression | None = None

    def __str__(self) -> str:
        text = self.name
        if self.fields:
            text += "(" + ", ".join(str(field) for field in self.fields) + ")"
        if self.value is not None:
            text += f" = {self.value}"
        return text


class EnumStatement(Statement):
    """An enum declaration, Rust/Java style.

    Examples:
        ``enum Color { Red, Green, Blue }`` gives plain variants.
        ``enum Figure { Circle(f64), Rect(f64, f64), Unit }`` gives
        variants with typed payloads.
        ``enum Port { Http = 80, Https = 443 }`` gives explicit discriminants.
    """

    name: str
    path: NamePath | None
    variants: list[EnumVariant]

    def __init__(
        self,
        name: str,
        variants: list[EnumVariant] | None = None,
        path: NamePath | None = None,
    ) -> None:
        self.name = name
        self.path = path
        self.variants = variants if variants is not None else []

    def __str__(self) -> str:
        return f"enum {self.name} {{ {', '.join(str(variant) for variant in self.variants)} }}"
