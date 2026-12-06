from __future__ import annotations

from typing import TYPE_CHECKING

from platinum.parser.ast.expression import Expression

if TYPE_CHECKING:
    from platinum.parser.ast.declare_function_statement import DeclareFunctionStatement


class MemberExpression(Expression):
    """An object member access: ``object.member`` or ``object.method(args)``.

    A class method receives the object implicitly as ``self``.
    """

    object: Expression
    member: str
    resolved_method: DeclareFunctionStatement | None

    def __init__(self, object: Expression, member: str) -> None:
        self.object = object
        self.member = member
        self.resolved_method = None

    def __str__(self) -> str:
        return f"{self.object}.{self.member}"
