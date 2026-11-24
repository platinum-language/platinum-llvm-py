from platinum.parser.ast.expression import Expression


class MemberExpression(Expression):
    """An object member access: ``object.member``."""

    object: Expression
    member: str

    def __init__(self, object: Expression, member: str) -> None:
        self.object = object
        self.member = member

    def __str__(self) -> str:
        return f"{self.object}.{self.member}"
