from platinum.parser.ast.statement import Statement
from platinum.parser.ast.type import Type


class TypeAliasStatement(Statement):
    """``type Name = Some::Type;`` — a named alias for a type.

    Example:
        ``type UserId = u64;`` -> alias ``UserId`` for ``u64``.
    """

    name: str
    aliased_type: Type

    def __init__(self, name: str, aliased_type: Type) -> None:
        self.name = name
        self.aliased_type = aliased_type

    def __str__(self) -> str:
        return f"type {self.name} = {self.aliased_type};"
