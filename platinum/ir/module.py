"""Core IR data model and textual printer."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class IrType:
    """IR type.

    kind: named | ptr | array | struct | enum | func | void | unknown
    """

    kind: str
    name: str = ""
    arguments: tuple["IrType", ...] = ()
    size: int | None = None

    def __str__(self) -> str:
        if self.kind == "named":
            text = self.name
            if self.arguments:
                text += "<" + ", ".join(str(a) for a in self.arguments) + ">"
            return text
        if self.kind == "ptr":
            return "*" + str(self.arguments[0])
        if self.kind == "array":
            text = "[" + str(self.arguments[0])
            if self.size is not None:
                text += f"; {self.size}"
            return text + "]"
        if self.kind == "func":
            params = ", ".join(str(a) for a in self.arguments[:-1])
            return f"func({params}) -> {self.arguments[-1]}"
        if self.kind == "union":
            return self.name or " | ".join(str(argument) for argument in self.arguments)
        if self.kind in ("struct", "enum"):
            return self.name
        return self.kind


VOID = IrType("void", "void")
I32 = IrType("named", "i32")
BOOL = IrType("named", "bool")


@dataclass
class IrValue:
    """An SSA-like value or named operand."""

    type: IrType
    name: str

    def __str__(self) -> str:
        return f"{self.type} {self.name}"


@dataclass(frozen=True)
class IrPhiIncoming:
    """A value and predecessor block feeding a phi instruction."""

    value: IrValue
    block_name: str

    def __str__(self) -> str:
        return f"[{self.value}, %{self.block_name}]"


@dataclass
class IrInstruction:
    """One IR instruction.

    op is a stable string: const, binop, unary, call, call_indirect,
    function_ref, make_struct, make_enum, make_union, extract_value,
    debug_print, index_ptr, zero_init, alloca, load, store, cast, phi, ret,
    br, cond_br.
    """

    op: str
    operands: list[IrValue | str | IrPhiIncoming] = field(default_factory=list)
    result: IrValue | None = None
    aux: str = ""

    def __str__(self) -> str:
        parts = [self.op]
        if self.aux:
            parts.append(self.aux)
        if self.operands:
            parts.append(" ".join(str(o) for o in self.operands))
        if self.result is not None:
            parts.append("=>")
            parts.append(str(self.result))
        return " ".join(parts)


@dataclass
class IrBlock:
    """A basic block with a name and instruction list."""

    name: str
    instructions: list[IrInstruction] = field(default_factory=list)

    def __str__(self) -> str:
        lines = [f"{self.name}:"]
        lines.extend(f"  {instruction}" for instruction in self.instructions)
        return "\n".join(lines)


@dataclass
class IrFunction:
    """An IR function."""

    name: str
    params: list[IrValue] = field(default_factory=list)
    return_type: IrType = VOID
    blocks: list[IrBlock] = field(default_factory=list)
    external_name: str | None = None
    link_library: str | None = None
    link_kind: str | None = None
    is_generic_external: bool = False

    @property
    def entry(self) -> IrBlock | None:
        return self.blocks[0] if self.blocks else None

    def __str__(self) -> str:
        params = ", ".join(str(p) for p in self.params)
        lines = [f"func {self.name}({params}) -> {self.return_type}"]
        for block in self.blocks:
            lines.append(str(block))
        lines.append("}")
        return "\n".join(lines)


@dataclass
class IrModule:
    """An IR compilation unit."""

    name: str
    source_path: str = "<unknown>"
    functions: dict[str, IrFunction] = field(default_factory=dict)
    globals: dict[str, IrValue] = field(default_factory=dict)
    types: dict[str, IrType] = field(default_factory=dict)

    def add_function(self, function: IrFunction) -> None:
        self.functions[function.name] = function

    def __str__(self) -> str:
        lines = [f"module {self.name} ({self.source_path})"]
        for value in self.globals.values():
            lines.append(f"global {value}")
        for type_ in self.types.values():
            lines.append(f"type {type_}")
        for function in self.functions.values():
            lines.append(str(function))
        return "\n".join(lines)


def print_ir(module: IrModule) -> str:
    """Return a stable textual representation of an IR module."""

    return str(module)
