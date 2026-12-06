from dataclasses import dataclass, field

from platinum.parser.ast.statement import Statement
from platinum.parser.ast.expression import Expression
from platinum.parser.ast.type import Type
from platinum.parser.ast.block_statement import BlockStatement


@dataclass
class PositionalArgument:
    """A required parameter ``name: Type``. Example: ``a: i32``."""

    name: str
    type: Type


@dataclass
class DefaultArgument:
    """A parameter with a default value ``name: Type = expr``. Example: ``b: i32 = 10``."""

    name: str
    type: Type
    default_value: Expression


@dataclass
class FuncParams:
    """Function parameters split into positional and defaulted lists.

    Example:
        ``(a: i32, b: i32 = 1)`` -> ``positional=[a]``, ``default=[b]``.
    """

    positional: list[PositionalArgument] = field(default_factory=list)
    default: list[DefaultArgument] = field(default_factory=list)

class DeclareFunctionStatement(Statement):
    """A function definition, external declaration, or interface signature.

    Examples:
        ``func add(a: i32, b: i32 = 1) -> i32 { return a + b; }`` — full form.
        ``func native_add(a: i32, b: i32) -> i32;`` — external signature.
        ``priv func helper() { }`` — private method inside a class.
        ``@inline pub func fast(x: i32) -> i32 { return x; }`` — with attributes.
        A body-less declaration ends with ``;`` and is resolved by the native runtime.
        Class methods have an implicit ``self`` bound to the receiver.
    """

    name: str
    parameters: FuncParams
    return_type: Type | None
    body: Statement | None
    type_parameters: tuple[str, ...]

    def __init__(
        self,
        name: str,
        parameters: FuncParams,
        return_type: Type | None = None,
        body: Statement | None = None,
        type_parameters: tuple[str, ...] = (),
    ) -> None:
        self.name = name
        self.parameters = parameters
        self.return_type = return_type
        self.body = body
        self.type_parameters = tuple(type_parameters)

    def __str__(self) -> str:
        return f"DeclareFunctionStatement(name={self.name}, parameters={self.parameters}, return_type={self.return_type}, body={self.body})"
