from platinum.parser.ast.statement import Statement
from platinum.parser.ast.name_path import NamePath


class ImportStatement(Statement):
    """An import: ``import a::b [as x];`` or ``from a::b import n1, n2;``.

    Examples:
        ``import std::io;`` -> ``module_path=std::io``, no alias, no names.
        ``import std::io as io;`` -> ``alias="io"``.
        ``from std::collections import List, Map;`` -> ``names=("List", "Map")``.
    """

    module_path: NamePath
    alias: str | None
    names: tuple[str, ...]

    def __init__(
        self,
        module_path: NamePath,
        alias: str | None = None,
        names: tuple[str, ...] = (),
    ) -> None:
        self.module_path = module_path
        self.alias = alias
        self.names = names

    def __str__(self) -> str:
        if self.names:
            return f"from {self.module_path} import {', '.join(self.names)};"
        alias = f" as {self.alias}" if self.alias is not None else ""
        return f"import {self.module_path}{alias};"
