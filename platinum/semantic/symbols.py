from dataclasses import dataclass, field
from enum import Enum

from platinum.parser.ast.node import Node


class SymbolKind(str, Enum):
    """Kinds of symbols stored in semantic scopes."""

    MODULE = "module"
    IMPORT = "import"
    TYPE = "type"
    STRUCT = "struct"
    ENUM = "enum"
    INTERFACE = "interface"
    CLASS = "class"
    FUNCTION = "function"
    VARIABLE = "variable"
    FIELD = "field"
    PARAMETER = "parameter"
    TYPE_PARAMETER = "type_parameter"
    MACRO = "macro"


class ScopeKind(str, Enum):
    """Kinds of lexical scopes."""

    MODULE = "module"
    BLOCK = "block"
    FUNCTION = "function"
    LOOP = "loop"
    CLASS = "class"


@dataclass
class Symbol:
    """A declaration known to semantic analysis."""

    name: str
    kind: SymbolKind
    node: Node | None = None
    type_annotation: object | None = None
    resolved_type: object | None = None
    attributes: list = field(default_factory=list)
    visibility: str = "pub"
    mutable: bool = False
    array_size: int | None = None


class Scope:
    """Lexical symbol scope with parent lookup."""

    def __init__(self, parent: "Scope | None" = None, kind: ScopeKind = ScopeKind.BLOCK) -> None:
        self.parent = parent
        self.kind = kind
        self.symbols: dict[str, Symbol] = {}
        self.labels: dict[str, object] = {}
        self.initialized: set[str] = set()

    def add(self, symbol: Symbol) -> bool:
        """Add a symbol if the name is not already declared in this scope."""
        if symbol.name in self.symbols:
            return False
        self.symbols[symbol.name] = symbol
        return True

    def lookup(self, name: str) -> Symbol | None:
        """Lookup a symbol by walking parent scopes."""
        scope: Scope | None = self
        while scope is not None:
            if name in scope.symbols:
                return scope.symbols[name]
            scope = scope.parent
        return None

    def add_label(self, label: str, node: object) -> bool:
        """Declare a loop label in this scope."""
        if label in self.labels:
            return False
        self.labels[label] = node
        return True

    def lookup_label(self, label: str) -> object | None:
        """Lookup a loop label through enclosing loop scopes."""
        scope: Scope | None = self
        while scope is not None:
            if scope.kind in (ScopeKind.LOOP, ScopeKind.FUNCTION):
                if label in scope.labels:
                    return scope.labels[label]
            scope = scope.parent
        return None
